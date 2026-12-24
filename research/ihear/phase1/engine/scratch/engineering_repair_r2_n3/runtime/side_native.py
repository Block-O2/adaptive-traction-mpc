"""Use the archived native adapter in this interpreter only."""
from pathlib import Path
import sys
def install(host=False):
    src=Path(__file__).resolve().parent/'side_backend'
    sys.path.insert(0,str(src))
    import native_interface_adapter as interface,native_single_step,native_soft_limits,native_small_kernels
    interface.install(so3=True)
    native_soft_limits.install()
    native_single_step.install()
    native_small_kernels.install(frames=True,features=False)
    if host:
        import causal_clock,service_clock
        causal_clock.install(integer_grid=False)
        service_clock.install(telemetry=False)
