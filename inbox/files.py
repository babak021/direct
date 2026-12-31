"""Ready files (voice, photo, PDF): one library used by the WhatsApp/Telegram templates and by the operator's manual replies."""
import base64
import json
import os
import subprocess
import tempfile
import uuid
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from automation import voice
from automation.models import Outbound, Rule
from core.security import to_int
from .models import ReadyFile

MB = 1024 * 1024
IMG_MAX, PDF_MAX = 8 * MB, 15 * MB
MAX_FILES = 300      # whole library
MAX_PICK = 5         # per template / per manual reply


def _image_meta(path):
    """Size + tiny preview: WhatsApp needs both to show the photo before it is downloaded. None = not a readable picture."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "json", path],
                           capture_output=True, text=True, timeout=30, check=True)
        s = json.loads(r.stdout)["streams"][0]
        t = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-vf", "scale=32:-2", "-frames:v", "1", "-f", "mjpeg", "-"],
                           capture_output=True, timeout=30, check=True).stdout
        return {"w": int(s["width"]), "h": int(s["height"]), "thumb": base64.b64encode(t).decode()}
    except (subprocess.SubprocessError, OSError, ValueError, KeyError, IndexError):
        return None


def _kind(head):
    """(kind, extension) from the first bytes; what is neither a picture nor a PDF is tried as audio."""
    if head.startswith(b"\xff\xd8\xff"):
        return "image", ".jpg"
    if head.startswith(b"\x89PNG"):
        return "image", ".png"
    if head.startswith(b"%PDF-"):
        return "pdf", ".pdf"
    return "voice", ""


def store(up, name=""):
    """Validate by content (never by the name), convert voice to the formats the apps accept, return the saved ReadyFile."""
    if ReadyFile.objects.count() >= MAX_FILES:
        raise ValidationError("فضای فایل‌های آماده پر است؛ چند فایل قدیمی را حذف کنید")
    kind, ext = _kind(up.read(12))
    up.seek(0)
    cap, what = {"image": (IMG_MAX, "عکس حداکثر ۸"), "pdf": (PDF_MAX, "فایل PDF حداکثر ۱۵"), "voice": (voice.MAX_BYTES, "فایل صوتی حداکثر ۲۰")}[kind]
    if up.size > cap:
        raise ValidationError(f"{what} مگابایت می‌تواند باشد")
    base = os.path.splitext(name or up.name or "")[0].replace("\x00", "").strip()[:100] or "فایل"
    rel, meta = uuid.uuid4().hex + ext, {}
    with tempfile.NamedTemporaryFile() as tmp:
        for ch in up.chunks():
            tmp.write(ch)
        tmp.flush()
        if kind == "voice":
            secs, rel = voice.duration(tmp.name), "voice/" + rel
            if secs is None:
                raise ValidationError("فقط ویس، عکس (jpg یا png) و PDF پذیرفته می‌شود")
            if secs > voice.MAX_S:
                raise ValidationError("ویس حداکثر ۲ دقیقه می‌تواند باشد")
            stem = os.path.join(settings.MEDIA_ROOT, rel)
            os.makedirs(os.path.dirname(stem), exist_ok=True)
            try:
                meta = {"s": voice.convert(tmp.name, stem)}
            except (subprocess.SubprocessError, OSError):
                voice.remove(stem)
                raise ValidationError("تبدیل ویس ناموفق بود") from None
        else:
            if kind == "image":
                meta = _image_meta(tmp.name)
                if meta is None:
                    raise ValidationError("این عکس خوانا نیست")
            tmp.seek(0)
            with open(os.path.join(settings.MEDIA_ROOT, rel), "wb") as out:
                while ch := tmp.read(MB):
                    out.write(ch)
    return ReadyFile.objects.create(name=base, kind=kind, path=rel, size=up.size, meta=meta)


def pick(ids):
    """Existing files for these ids, in the given order, without repeats."""
    ids = list(dict.fromkeys(i for i in (to_int(str(x)) for x in ids) if i))
    by = ReadyFile.objects.in_bulk(ids)
    return [by[i] for i in ids if i in by]


def listing():
    return [f.as_dict() for f in ReadyFile.objects.all()]


def _delete(f):
    used = list(Rule.objects.filter(files__contains=[f.pk]).values_list("name", flat=True)[:3])
    if used:
        raise ValidationError("این فایل در قالب «" + "»، «".join(used) + "» استفاده شده؛ اول آن را از قالب بردارید")
    if Outbound.objects.filter(extra__fid=f.pk, status__in=("pending", "held", "sending")).exists():
        raise ValidationError("این فایل در صف ارسال است؛ بعد از ارسال حذفش کنید")
    full = os.path.join(settings.MEDIA_ROOT, f.path)
    f.delete()
    if f.kind == "voice":
        voice.remove(full)
    elif os.path.exists(full):
        os.remove(full)


@login_required
@require_POST
def upload(request):
    up = request.FILES.get("file")
    if not up:
        return JsonResponse({"error": "فایلی انتخاب نشده است"}, status=400)
    try:
        return JsonResponse(store(up, request.POST.get("name", "")).as_dict())
    except ValidationError as e:
        return JsonResponse({"error": " ".join(e.messages)}, status=400)
    except OSError:
        return JsonResponse({"error": "ذخیره نشد؛ فضای سرور را بررسی کنید"}, status=507)


@login_required
def page(request, chan):
    if request.method == "POST":
        f = get_object_or_404(ReadyFile, pk=to_int(request.POST.get("id")))
        try:
            if request.POST.get("act") == "delete":
                _delete(f)
                messages.success(request, "فایل حذف شد")
            elif request.POST.get("act") == "rename":
                name = request.POST.get("name", "").strip()[:100]
                if not name:
                    raise ValidationError("نام فایل را بنویسید")
                f.name = name
                f.save(update_fields=["name"])
                messages.success(request, "نام فایل ذخیره شد")
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
        return redirect(request.path)
    from .views import unread_counts
    return render(request, "ready_files.html", {"p": chan, "tab": "files", "files": ReadyFile.objects.all(),
                                                "p_total": {chan: unread_counts().get((chan, "dm"), 0)}})
