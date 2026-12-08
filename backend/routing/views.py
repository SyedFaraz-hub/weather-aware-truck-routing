import json

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from . import planner, providers


def _error(message: str, status: int) -> JsonResponse:
    return JsonResponse({"error": message}, status=status)


@require_GET
def health(request):
    return JsonResponse({"status": "ok"})


@require_GET
def geocode_view(request):
    """Place suggestions for the origin/destination boxes."""
    try:
        places = providers.geocode_search(request.GET.get("q", ""), limit=5)
    except providers.ProviderError as exc:
        return _error(str(exc), exc.status)
    return JsonResponse({"results": [{"label": p.label, "lat": p.lat, "lon": p.lon} for p in places]})


@csrf_exempt
@require_POST
def plan_view(request):
    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return _error("Request body must be JSON", 400)
    if not isinstance(payload, dict):
        return _error("Request body must be a JSON object", 400)
    try:
        params = planner.parse_params(payload)
        return JsonResponse(planner.plan_trip(params))
    except planner.PlanError as exc:
        return _error(str(exc), exc.status)
    except providers.ProviderError as exc:
        return _error(str(exc), exc.status)
