"""External acquisition starts at the actual boundary. Materialize traces afterwards."""
from brake import *
class Immediate(Parking):
    def materialize(self):
        if self.trip is None:return super().materialize()
        # Keep the same physical guard records in their numeric store. Do NOT
        # format any task traces, resolve file paths or write logs on the trip.
        self.deferred_states=self.trace_size
        self.actual.observe=self.saved_observe
        self.d['observer'].update=self.original_update
        self.sensor.read_sensor=self.cuff_backup
    def stop(self):
        w=self.w
        begin=len(w.native_states);j=self.orig_h
        try:super().stop()
        finally:
            # External steps used the native owner and original writer directly.
            # Merge the two ordered log spans offline, never alias later states.
            h=self.actual.interface_history
            tail=w.native_states[begin:]
            first_ext_step=self.signal['before']
            del w.native_states[begin:]
            extra=h[j:];del h[j:]
            super().materialize()
            require(len(w.native_states)==first_ext_step,'EARLY_MATERIALIZE')
            w.native_states.extend(tail)
            for x in extra:
                if x['time_s']>h[-1]['time_s']+1e-12:h.append(x)
            require(len(w.native_states)==w.steps and len(h)==w.steps+1,'EXTERNAL_LOG')
            self.deferred_states=0
if __name__=='__main__':trial(int(sys.argv[1]),int(sys.argv[2]),cls=Immediate,setup=setup_brake)
