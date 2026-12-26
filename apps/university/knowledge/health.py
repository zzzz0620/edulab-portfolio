"""A liveness endpoint: does not claim Neo4j or an external model is ready."""
from django.http import JsonResponse


def healthz(request):
    return JsonResponse({"status": "ok", "service": "university"})
