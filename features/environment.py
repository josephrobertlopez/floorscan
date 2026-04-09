import tempfile
import os

def before_scenario(context, scenario):
    context.tmpdir = tempfile.mkdtemp()
    context.warnings = []
    context.exit_code = 0
    context.peak_vram = 0.0
    context.mean_vram = 0.0
    context.elapsed = 0.0
    context.layout = None
    context.layout_text = ""
    context.point_cloud = None
    context.oom_detected = False
    context.fallback_used = False
    context.logs = []

def after_scenario(context, scenario):
    import shutil
    if hasattr(context, 'tmpdir') and os.path.exists(context.tmpdir):
        shutil.rmtree(context.tmpdir, ignore_errors=True)
