"""请求级 LLM 配置中间件：把当前登录用户的模型切换配置写入线程本地存储。

这样 llm_client 的 chat / chat_stream 无需在每个调用点显式传参，即可按用户
动态使用其自定义 API 或本地模型；未登录 / 未切换时回退全局 settings 默认。
"""
from .llm_client import set_user_llm_config


class LLMConfigMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        config = None
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated:
            try:
                config = user.userprofile.get_llm_config()
            except Exception:
                config = None
        set_user_llm_config(config)

        # 注意：不要在这里清空线程配置——流式响应（StreamingHttpResponse）的
        # 生成器会在视图返回后、同线程内被消费，届时仍需读取该配置；
        # 下一个请求会在 __call__ 开头覆盖写入，不会串号。
        return self.get_response(request)
