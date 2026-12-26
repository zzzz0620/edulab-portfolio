import os
from neo4j import GraphDatabase

class Neo4jKnowledgeGraph:
    """
    课程知识图谱 Neo4j 数据库操作工具类
    封装所有赛题需要的数据库操作，供后端接口调用
    """

    def __init__(self, uri=None, user=None, password=None):
        """
        初始化数据库连接
        :param uri: Neo4j 连接地址，Docker部署默认本地7687端口
        :param user: 用户名
        :param password: 密码
        """
        uri = uri or os.environ.get('NEO4J_URI', 'bolt://localhost:7687')
        user = user or os.environ.get('NEO4J_USER', 'neo4j')
        password = password or os.environ.get('NEO4J_PASSWORD', '')
        if not password:
            raise RuntimeError('Set NEO4J_PASSWORD in your local .env to enable graph features.')
        self.driver = GraphDatabase.driver(uri, auth=(user, password), connection_timeout=5)

    def close(self):
        """关闭数据库连接，程序退出时调用"""
        self.driver.close()

    def get_course_graph(self, course_id):
        """
        获取指定课程的完整图谱数据（前端可视化用）
        :param course_id: 课程ID
        :return: 节点列表 + 边列表，直接传给ECharts/AntV G6渲染
        """
        with self.driver.session() as session:
            result = session.run(
                """
                MATCH (c:Course {course_id: $course_id})-[:CONTAINS*]->(kp:KnowledgePoint)
                OPTIONAL MATCH (kp)-[r]->(kp2:KnowledgePoint)
                RETURN kp, type(r) AS rel_type, kp2
                """,
                course_id=course_id
            )
            nodes = []
            edges = []
            node_ids = set()
            for record in result:
                kp = record["kp"]
                # 去重添加节点
                if kp["kp_id"] not in node_ids:
                    nodes.append({
                        "id": kp["kp_id"],
                        "name": kp["kp_name"],
                        "category": kp["category"],
                        "difficulty": kp["difficulty"],
                        "content": kp["content"]
                    })
                    node_ids.add(kp["kp_id"])
                # 添加关系边
                if record["kp2"]:
                    edges.append({
                        "source": kp["kp_id"],
                        "target": record["kp2"]["kp_id"],
                        "type": record["rel_type"]
                    })
            return {"nodes": nodes, "edges": edges}

    def get_knowledge_point_detail(self, kp_name):
        """查询单个知识点详情"""
        with self.driver.session() as session:
            result = session.run(
                """
                MATCH (kp:KnowledgePoint {kp_name: $kp_name})
                RETURN kp.kp_name AS name, kp.category AS category, 
                       kp.difficulty AS difficulty, kp.content AS content
                """,
                kp_name=kp_name
            )
            record = result.single()
            return dict(record) if record else None

    def recommend_learning_path(self, mastered_ids):
        """
        个性化学习路径推荐
        :param mastered_ids: 已掌握的知识点ID列表
        :return: 按优先级排序的推荐知识点列表
        """
        with self.driver.session() as session:
            result = session.run(
                """
                MATCH (mastered:KnowledgePoint)
                WHERE mastered.kp_id IN $mastered_ids
                MATCH (mastered)-[:PREREQUISITE]->(next:KnowledgePoint)
                WHERE NOT next.kp_id IN $mastered_ids
                WITH next, count(mastered) AS match_count
                ORDER BY match_count DESC, next.difficulty ASC
                RETURN next.kp_name AS name, next.content AS content, next.difficulty AS difficulty, next.kp_id AS kp_id
                """,
                mastered_ids=mastered_ids
            )
            return [dict(record) for record in result]

    def rag_search(self, keyword, course_id=None):
        """
        RAG检索：根据关键词查找相关知识点
        :param keyword: 用户问题关键词
        :param course_id: 可选，限定课程范围
        :return: 相关知识点内容列表
        """
        import re

        # 拆词：英文按空格/标点拆，中文按2-3字滑动窗口拆
        words = set()

        # 1. 完整关键词
        words.add(keyword)

        # 2. 按标点拆分
        for part in re.split(r'[？?，,。！!\s]+', keyword):
            part = part.strip()
            if len(part) >= 2:
                words.add(part)

        # 3. 中文滑动窗口：生成所有2字和3字片段
        for i in range(len(keyword) - 1):
            words.add(keyword[i:i+2])
        for i in range(len(keyword) - 2):
            words.add(keyword[i:i+3])

        # 4. 英文单词
        eng_words = re.findall(r'[a-zA-Z]+', keyword)
        for w in eng_words:
            if len(w) >= 2:
                words.add(w)
                words.add(w.upper())

        # 过滤太短的
        search_words = [w for w in words if len(w) >= 2][:15]

        with self.driver.session() as session:
            params = {"keyword": keyword}
            conditions = ["(kp.kp_name CONTAINS $keyword OR kp.content CONTAINS $keyword)"]

            for i, w in enumerate(search_words):
                pname = f"w{i}"
                params[pname] = w
                conditions.append(f"(kp.kp_name CONTAINS ${pname} OR kp.content CONTAINS ${pname})")

            where_clause = " OR ".join(conditions)

            if course_id:
                params["course_id"] = course_id
                query = (
                    f"MATCH (c:Course {{course_id: $course_id}})-[:CONTAINS*]->(kp:KnowledgePoint) "
                    f"WHERE {where_clause} "
                    f"RETURN DISTINCT kp.kp_name AS name, kp.content AS content LIMIT 5"
                )
            else:
                query = (
                    f"MATCH (kp:KnowledgePoint) "
                    f"WHERE {where_clause} "
                    f"RETURN kp.kp_name AS name, kp.content AS content LIMIT 5"
                )

            result = session.run(query, **params)
            return [dict(record) for record in result]


# ========== 测试代码：运行后会自动执行下面的内容 ==========
if __name__ == "__main__":
    # 1. 连接数据库（你的Docker Neo4j参数已经默认填好了，不用改）
    db = Neo4jKnowledgeGraph()

    print("===== 1. 查询课程完整图谱 =====")
    graph_data = db.get_course_graph("course_db001")
    print(f"节点总数：{len(graph_data['nodes'])} 个")
    print(f"关系总数：{len(graph_data['edges'])} 条")

    print("\n===== 2. 查询单个知识点详情 =====")
    kp_detail = db.get_knowledge_point_detail("关系代数")
    print(f"知识点名称：{kp_detail['name']}")
    print(f"类型：{kp_detail['category']}")
    print(f"难度：{kp_detail['difficulty']}")
    print(f"详情：{kp_detail['content']}")

    print("\n===== 3. 个性化学习路径推荐 =====")
    # 模拟已掌握：数据、数据库 两个知识点
    recommend_list = db.recommend_learning_path(["kp001", "kp002"])
    print("推荐你下一步学习：")
    for item in recommend_list:
        print(f"- {item['name']}（难度{item['difficulty']}）：{item['content']}")

    print("\n===== 4. RAG智能问答检索 =====")
    rag_result = db.rag_search("主键")
    print("检索到相关知识点：")
    for item in rag_result:
        print(f"- {item['name']}：{item['content']}")

    # 关闭数据库连接
    db.close()
    print("\n✅ 所有测试完成，数据库连接正常！")