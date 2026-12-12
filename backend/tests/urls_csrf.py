"""A non-API, CSRF-protected view used by the CSRF failure-page test."""

from django.http import HttpResponse
from django.urls import path
from django.views.decorators.csrf import csrf_protect


@csrf_protect
def protected(request):
    return HttpResponse("ok")


urlpatterns = [path("html-form/", protected)]
