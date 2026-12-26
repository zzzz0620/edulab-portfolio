window.UNIVERSITY_DATA = {nodes: [
    {id:'database',name:'数据库基础',category:'基础概念',x:100,y:245,text:'数据库是有组织地保存和管理数据的集合。数据库管理系统负责数据访问、约束、一致性与并发控制。',example:'课程、学生和选课记录，可以分别用表表示，并通过标识字段建立关联。'},
    {id:'relation',name:'关系模型',category:'数据建模',x:240,y:115,text:'关系模型用二维表描述数据。行表示记录，列表示属性；键和约束帮助维护数据的一致性。',example:'学生表中，每一行对应一位学生；学号可以作为主键。'},
    {id:'key',name:'主键与外键',category:'数据建模',x:410,y:75,text:'主键唯一标识一条记录。外键引用另一张表的候选键，用于维护表与表之间的引用完整性。',example:'选课表中的学生编号引用学生表的主键，从而避免出现不存在的学生的选课记录。'},
    {id:'sql',name:'SQL 查询',category:'查询语言',x:300,y:245,text:'SQL 用声明式语句描述需要哪些数据。SELECT、WHERE、GROUP BY 等子句分别完成投影、筛选与分组。',example:'SELECT name FROM students WHERE grade = 2; 筛选二年级学生的姓名。'},
    {id:'join',name:'多表连接',category:'查询语言',x:555,y:155,text:'连接通过关联条件组合多张表的记录。内连接保留匹配行，外连接还会保留指定一侧未匹配的行。',example:'学生表与选课表通过学生编号连接，可以查看每位学生选择了哪些课程。'},
    {id:'index',name:'索引',category:'查询优化',x:480,y:300,text:'索引是帮助快速定位记录的辅助结构。它能改善合适的查询，但需要额外存储空间和写入维护成本。',example:'频繁按照学号查找学生时，学号索引可能减少需要扫描的记录数。'},
    {id:'plan',name:'执行计划',category:'查询优化',x:595,y:390,text:'执行计划描述数据库准备如何执行查询，例如扫描方式、连接顺序与索引选择。应结合实际数据和执行统计分析。',example:'使用 EXPLAIN 观察查询是否选择索引，并结合数据分布判断是否需要调整。'},
    {id:'transaction',name:'事务',category:'可靠性',x:205,y:375,text:'事务把多项操作组织为一个逻辑工作单元。ACID 分别强调原子性、一致性、隔离性与持久性。',example:'转账中的扣款和入账应该一起成功或一起回滚，不能只完成其中一步。'},
    {id:'isolation',name:'并发与隔离',category:'可靠性',x:365,y:420,text:'多个事务同时执行时，隔离级别规定彼此能观察到哪些变化，需要权衡并发性能与一致性要求。',example:'同一笔库存被多个请求同时读取并修改时，需要正确的事务与并发控制。'},
    {id:'normal',name:'数据库规范化',category:'数据建模',x:565,y:65,text:'规范化依据函数依赖组织关系，减少冗余及更新异常。具体范式的选择还应结合业务查询与维护成本。',example:'把部门名称从每条员工记录中分离到部门表，可以减少部门改名时的重复更新。'},
    {id:'er',name:'实体关系设计',category:'数据建模',x:105,y:70,text:'实体关系设计先识别业务对象、属性及联系，再将业务模型映射为关系表和约束。',example:'学生和课程之间是多对多关系，可以通过选课实体记录选课时间和成绩。'},
    {id:'recovery',name:'日志与恢复',category:'可靠性',x:80,y:440,text:'数据库通过日志、检查点与恢复机制，应对事务中断和进程故障。备份与恢复演练也是可靠性的一部分。',example:'事务提交后的变更需要在故障恢复后保留；未提交的变化则需要正确处理。'}
  ], edges: [['database','relation'],['database','er'],['er','relation'],['relation','key'],['relation','sql'],['key','join'],['sql','join'],['sql','index'],['index','plan'],['join','plan'],['relation','normal'],['database','transaction'],['transaction','isolation'],['transaction','recovery']]};
