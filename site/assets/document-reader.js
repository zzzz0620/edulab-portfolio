/* Local text extraction. Documents never leave this browser. */
(() => {
  const MAX_BYTES = 5 * 1024 * 1024;
  const MAX_TEXT = 120000;
  const clean = value => value.replace(/\r\n?/g, '\n').replace(/\u0000/g, '').trim();
  async function read(file) {
    if (!file || file.size === 0) throw new Error('文件为空，请选择包含课程内容的资料。');
    if (file.size > MAX_BYTES) throw new Error('演示版支持 5 MB 以内的资料，请拆分后重试。');
    const ext = file.name.split('.').pop().toLowerCase();
    let text = '', note = '';
    if (['txt', 'md'].includes(ext)) {
      const bytes = await file.arrayBuffer();
      try { text = new TextDecoder('utf-8', {fatal: true}).decode(bytes); }
      catch { text = new TextDecoder('gb18030').decode(bytes); }
    } else if (ext === 'docx') {
      const zip = await JSZip.loadAsync(await file.arrayBuffer());
      const entry = zip.file('word/document.xml');
      if (!entry) throw new Error('未找到 Word 正文，请确认文件是有效的 DOCX。');
      if (entry._data?.uncompressedSize > 4 * 1024 * 1024) throw new Error('Word 正文过长，请拆分文档后上传。');
      const xml = await entry.async('string');
      if (xml.length > 4 * 1024 * 1024) throw new Error('Word 正文过长，请拆分文档后上传。');
      const dom = new DOMParser().parseFromString(xml, 'application/xml');
      if (dom.querySelector('parsererror')) throw new Error('Word 文档结构无法解析。');
      const ns = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';
      text = [...dom.getElementsByTagNameNS(ns, 'p')].map(p => {
        const line = [...p.getElementsByTagNameNS(ns, 't')].map(t => t.textContent).join('');
        const style = p.getElementsByTagNameNS(ns, 'pStyle')[0]?.getAttributeNS(ns, 'val') || '';
        return /^heading[1-6]$|^标题[1-6]$/i.test(style) ? '# ' + line : line;
      }).join('\n');
    } else if (ext === 'pdf') {
      if (location.protocol === 'file:') throw new Error('PDF 解析需使用本地预览地址或 GitHub Pages。请通过 python scripts/serve.py 启动后再上传。');
      const pdfjs = await import('./vendor/pdf.min.mjs');
      pdfjs.GlobalWorkerOptions.workerSrc = new URL('./vendor/pdf.worker.min.mjs', document.currentScript?.src || new URL('assets/document-reader.js', location.href)).href;
      const task = pdfjs.getDocument({data: new Uint8Array(await file.arrayBuffer()),
        cMapUrl: new URL('assets/vendor/cmaps/', location.href).href, cMapPacked: true,
        standardFontDataUrl: new URL('assets/vendor/standard_fonts/', location.href).href,
        isEvalSupported: false, useSystemFonts: true});
      let doc;
      try {
        doc = await task.promise;
        if (doc.numPages > 40) throw new Error('演示版最多解析 40 页 PDF，请选择较短的课程章节。');
        const pages = [];
        for (let i = 1; i <= doc.numPages; i++) {
          const page = await doc.getPage(i), content = await page.getTextContent();
          let lines = '', previousY = null;
          for (const item of content.items) {
            if (!('str' in item)) continue;
            const y = item.transform?.[5];
            if (previousY !== null && y !== undefined && Math.abs(y - previousY) > 3) lines += '\n';
            lines += item.str + (item.hasEOL ? '\n' : ' '); previousY = y;
          }
          pages.push(lines); page.cleanup();
        }
        text = pages.join('\n\n'); note = `已读取 ${doc.numPages} 页 PDF。`;
      } catch (error) {
        if (error.name === 'PasswordException') throw new Error('该 PDF 需要密码，请上传你已解锁的课程资料。');
        throw error;
      } finally { if (doc) await doc.destroy(); else await task.destroy(); }
    } else { throw new Error('请上传 TXT、Markdown、DOCX 或文本型 PDF。'); }
    text = clean(text);
    if (text.length < 20) throw new Error('可读取的文字过少。扫描件需要 OCR，请改用文本型 PDF、Word 或粘贴正文。');
    if (text.length > MAX_TEXT) throw new Error('正文超过 12 万字，请按课程章节拆分资料。');
    return {text, note: `${note}识别到 ${text.length} 个字符。`};
  }

  function extract(text, knownNodes = []) {
    const lines = clean(text).split('\n').map(s => s.trim()).filter(Boolean);
    const candidates = [], seen = new Set();
    const add = (name, description, evidence, prerequisite = '') => {
      name = name.replace(/^知识点\s*[：:]\s*/, '').replace(/[。；;]$/, '').trim();
      if (name.length < 2 || name.length > 40 || seen.has(name.toLowerCase())) return;
      seen.add(name.toLowerCase());
      candidates.push({name, text: description.trim().slice(0, 1800), evidence: evidence.slice(0, 300), prerequisite});
    };
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      if (/^(前置|先修|来源|作者|日期|课程|示例|例子)\s*[：:]/.test(line)) continue;
      const heading = line.match(/^(?:#{1,6}\s+|第[一二三四五六七八九十\d]+[章节]\s*|\d+(?:\.\d+)*[.、)）\s]\s*)(.{2,40})$/);
      const definition = line.match(/^(.{2,40}?)[：:]\s*(.{5,})$/);
      if (heading) {
        const following = [];
        for (let j = i + 1; j < Math.min(lines.length, i + 6); j++) {
          if (/^(?:#{1,6}\s|\d+[.、)）]\s|第[一二三四五六七八九十\d]+[章节])/.test(lines[j])) break;
          following.push(lines[j]);
        }
        const pre = following.join('\n').match(/(?:前置|先修)\s*[：:]\s*([^\n。；;]+)/)?.[1] || '';
        add(heading[1], following.filter(l=>!/^(前置|先修)\s*[：:]/.test(l)).join('\n'), line, pre);
      } else if (definition) {
        const pre = lines[i+1]?.match(/^(?:前置|先修)\s*[：:]\s*(.+)/)?.[1] || '';
        add(definition[1], definition[2], line, pre);
      }
    }
    for (const node of knownNodes) {
      const line = lines.find(l => l.toLowerCase().includes(node.name.toLowerCase()) && l.length > node.name.length + 5);
      if (line) add(node.name, line, line);
    }
    return {candidates: candidates.slice(0,24), total: candidates.length};
  }
  window.DocumentReader = {read, extract};
})();
