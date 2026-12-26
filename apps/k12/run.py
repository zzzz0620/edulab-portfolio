"""
run.py —— 一键启动「K12 AI 通识课教学助手」

用法：
  python run.py            # 启动 Web 服务，浏览器打开 http://127.0.0.1:8000
  python run.py --demo     # 快速自检（离线跑通核心链路，不开服务）

配置真实大模型（可选，用于更高质回答）：
  set AI_TUTOR_PROVIDER=deepseek
  set AI_TUTOR_API_KEY=sk-xxx
  set AI_TUTOR_BASE_URL=https://api.deepseek.com/v1
  或直接用本地 Ollama：set AI_TUTOR_PROVIDER=ollama
未配置时自动进入离线演示模式，原型不依赖任何 Key 即可完整演示。
"""
from __future__ import annotations
import sys


def _banner():
    import config
    print("=" * 66)
    print("  K12 AI 通识课教学助手 · 竞赛编号 JBGS-2026-02")
    print(f"  模型通道：{config.LLM_PROVIDER}  端口：{config.PORT}")
    print("  浏览器打开：http://127.0.0.1:%d" % config.PORT)
    print("=" * 66)


def _ensure_deps():
    missing = []
    for m in ("fastapi", "uvicorn"):
        try:
            __import__(m)
        except Exception:
            missing.append(m)
    if missing:
        print("[依赖] 缺少：", ", ".join(missing), "→ 请执行：pip install -r requirements.txt")
        return False
    return True


def demo():
    """离线快速自检：跑通四老师 + 多模态 + 个性化闭环核心链路。"""
    from core import agent_manager
    from core.personalization import get_store
    from core.multimodal import (dialogue_qa, material_gen, picture_book,
                                 game_exercise, animation_explain)
    mgr = agent_manager.get_manager()
    uid = "demo_student"
    store = get_store()
    p = store.load(uid); p.stage = "L3"; store.save(p)

    print("\n① 四老师调度")
    for msg in ("什么是机器学习", "开始学习神经网络", "考考我", "带我编程实践"):
        r = mgr.handle(uid, msg)
        print(f"   [{r['teacher_info']['icon']}{r['teacher_info']['name']}] {msg} → 命中模块:{r.get('module_id')}")

    print("\n② 多模态产物")
    m = "neural_network"
    print("   PPT:", material_gen.generate_ppt(m, "L3")["filename"])
    print("   Word:", material_gen.generate_word(m, "L3")["filename"])
    print("   动画:", animation_explain.generate_animation(m, "L3")["filename"])
    pb = picture_book.generate_picture_book("what_is_ai", "L1")
    print("   绘本:", pb["filename"])

    print("\n③ 游戏化练习 + AI 批改 + 个性化闭环")
    g = mgr.handle(uid, "考考我神经网络", module_id="neural_network")
    subs = [{"id": f"level_{i+1}", "answer": lv["answer"]} for i, lv in enumerate(g["game"]["levels"])]
    grade = mgr.grade(uid, "neural_network", subs, game=g["game"])
    print(f"   批改得分 {grade['score']}，星 {grade['stars']}，建议难度 {grade['suggested_difficulty']}")
    recs = store.load(uid).get_recommendations(2)
    for r in recs:
        print(f"   推荐: {r['title']}（{r['type']}）{r['reason']}")

    print("\n✅ 核心链路离线全部跑通。运行 python run.py 启动网页演示。")


def main():
    _banner()
    if "--demo" in sys.argv:
        demo()
        return
    if not _ensure_deps():
        return
    import config
    import uvicorn
    # 让离线 mock 也能基于知识库作答（鲁棒性）
    from core import agent_manager
    from core.llm_backend import get_backend
    get_backend().set_mock_responder(lambda msgs: "（离线模板已就绪）")
    uvicorn.run("web.app:app", host=config.HOST, port=config.PORT, reload=False)


if __name__ == "__main__":
    main()
