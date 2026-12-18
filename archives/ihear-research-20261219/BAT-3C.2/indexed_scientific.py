from indexing import receipt_position
class Indexed:
    def apply(self, command, apply, *, source_sample_time_s, commit=None,
              catchup=True, prepared=None):
        receipt = prepared if prepared is not None else self.prepare_apply(
            command, source_sample_time_s=source_sample_time_s)
        if self.steps % self.sensor_steps:
            raise RuntimeError("SCIENTIFIC_WRITE_OFF_GRID")
        if float(self.plant.data.time) - source_sample_time_s >= .100 - 1e-12:
            receipt["cancelled_before_write_reason"] = "STALE_SIMULATED_SOURCE_MAXIMUM_AGE"
            raise RuntimeError("STALE_SIMULATED_SOURCE_MAXIMUM_AGE")
        if receipt_position(self,receipt)!=self.active_receipt_index+1 or receipt.get("applied") is not False:
            raise RuntimeError("NOT_FRESH_RECEIPT")
        old_ctrl = self.plant.data.ctrl.copy() if hasattr(self.plant.data, "ctrl") else None
        names = ("last_joint_torque", "last_unclipped_joint_torque", "last_force", "last_moment")
        old_fields = {name: getattr(self.plant, name).copy() for name in names
                      if hasattr(self.plant, name)}
        try:
            try:
                apply()
            except BaseException:
                if old_ctrl is not None:
                    self.plant.data.ctrl[:] = old_ctrl
                for name, value in old_fields.items():
                    setattr(self.plant, name, value)
                receipt["failed_write_rolled_back_before_physics"] = True
                raise
            receipt.update(applied=True, apply_ns=self.clock())
            self.active_receipt_index = receipt_position(self,receipt)
            receipt["conservative_activation_ns"] = receipt["apply_ns"]
            receipt["sensor_age_at_apply_ms"] = 1000.0 * (
                float(self.plant.data.time) - source_sample_time_s)
            receipt["host_sensor_age_at_apply_ms_profile"] = (
                receipt["apply_ns"] - receipt["source_capture_ns"]) / 1e6
            receipt["host_write_minus_effective_grid_ns"] = 0
            if commit is not None:
                commit(receipt)
        except BaseException as error:
            receipt["exception"] = f"{type(error).__name__}:{error}"
            error.applied_receipt = receipt
            raise
        finally:
            receipt["return_ns"] = self.clock()
        return receipt

