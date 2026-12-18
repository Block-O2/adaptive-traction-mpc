"""3B native gate. Fixed-size rows in lieu of np.r_; exact same checks."""
import numpy as np
from profiling import meter
from traction_mpc_stage5.full3d_adaptive_integration_v1 import runtime as rt


class DiagnosticFailure(RuntimeError):
    pass


class CompactGuard:
    parts = ('thigh_geom', 'shank_geom', 'sleeve_geom', 'stage5_cuff_bar_geom', 'cuff_adapter_geom')

    def __init__(self, loc, tx):
        self.runtime = loc['runtime']
        self.wall = self.runtime['wall_session']
        if not self.wall.scientific or self.wall.sensor_steps != 20 or self.wall.dt != .00025:
            raise RuntimeError('SCIENTIFIC_GRID_REQUIRED')
        self.tx = tx
        self.plant = self.runtime['plant']
        self.spec = loc['spec']
        self.env = loc['clearance'].envelope
        self.config = loc['config']
        self.rom = np.array(self.spec.q_bounds_rad).copy()
        self.rom[:, 0] = np.maximum(self.rom[:, 0], self.runtime['model'].q_min_rad)
        self.rom[:, 1] = np.minimum(self.rom[:, 1], self.runtime['model'].q_max_rad)
        self.ids = [self.plant.model.geom(k).id for k in self.parts]
        self.size = self.plant.model.geom_size[self.ids, :2]
        import mujoco
        self.capsules = self.plant.model.geom_type[self.ids] == mujoco.mjtGeom.mjGEOM_CAPSULE
        self.first_receipt = self.wall.active_receipt_index
        self.initial_step = self.wall.steps
        self.fast = []
        self.native = []
        self.failure = None
        self.writer = self.plant.apply_executable_command
        self.step = self.wall._step
        self.plant.apply_executable_command = self.write
        self.wall._step = self.checked_step
        self.runtime['supervisor']._enter_brake = lambda track_reference, trigger: self.fail(trigger)
        self.runtime['supervisor']._brake = lambda **kw: self.fail('SUPERVISOR_BRAKE')

    def fail(self, reason):
        if self.failure is None:
            self.failure = str(reason)
        self.tx.revoked = True
        self.runtime['stage1g_owner_revoked'] = self.failure
        raise DiagnosticFailure(self.failure)

    def write(self, command):
        with meter('fast_prewrite'):
            if self.tx.revoked:
                self.fail('TRACK_REVOKED')
            prior = self.wall.applied_commands[self.wall.active_receipt_index]
            now = float(self.plant.data.time)
            obs, interface, measurement = self.current
            split = self.runtime['monitor'].latest
            if (not prior['applied'] or prior['native_steps'] != 20 or prior['end_physics_s'] != now
                    or measurement.sample_time_s != now or obs.sample_timestamp_s != now
                    or split.sample_timestamp_s != now or not split.fast_motion_valid
                    or not np.array_equal(prior['command_torque_nm'], self.plant.last_joint_torque)):
                self.fail('STALE_ESTIMATE_OR_PREDECESSOR')
            q, v = np.split(obs.as_array(), 2)
            measured = np.r_[interface.measured_force_world_n, interface.measured_moment_world_nm]
            # Rebase both final executable commands to the same current human point,
            # using the robot attachment position measured at each command's source.
            point = interface.human_position_world_m
            force = command.force_total_n
            old_force = np.array(prior['selected_command_force_total_n'])
            old_moment = prior['selected_command_moment_total_nm'] + np.cross(
                prior['command_source_robot_point_m'] - point, old_force)
            moment = command.moment_total_nm + np.cross(measurement.attachment_position_m-point, force)
            delta = np.r_[force-old_force, moment-old_moment]
            model = self.runtime['model']
            tau = model.geometry.generalized_input_from_wrench(q, delta[:3], delta[3:])
            a = split.fast_motion_acceleration_rad_s2 + np.linalg.solve(model.mass_matrix(q), tau)
            dt = self.wall.sensor_steps*self.wall.dt
            end_v = v+a*dt
            end_q = q+(v+.5*a*dt)*dt
            # Interior turning points of the quadratic prediction bound each axis ROM.
            turn = np.clip(np.divide(-v, a, out=np.zeros_like(v), where=a != 0), 0, dt)
            poses = q + (v+.5*turn[:, None]*a)*turn[:, None]
            qs = np.vstack((q, poses, end_q))
            gaps = {k: float(np.min(z)) for k,z in self.env.margins(qs).items()}
            predicted = measured+delta
            torque = command.joint_torque_command_nm
            row = dict(time=now, predecessor=prior['receipt_index'], q=q, v=v, predicted_a=a,
                       predicted_q=end_q, predicted_v=end_v, measured_wrench=measured,
                       predicted_wrench=predicted, min_sampled_gap_m=gaps, torque=torque.copy())
            self.fast.append(row)
            if not np.isfinite(np.r_[qs.ravel(), end_v, a, measured, predicted, torque,
                                     list(gaps.values())]).all(): self.fail('NONFINITE_FAST')
            if not np.allclose(torque,command.unclipped_joint_torque_nm,rtol=0,atol=1e-10):
                self.fail('SATURATED_COMMAND_RESPONSE_UNAVAILABLE')
            if min(gaps.values()) < 0: self.fail('FAST_CALIBRATED_CLEARANCE')
            if np.any(qs < self.rom[:,0]) or np.any(qs > self.rom[:,1]): self.fail('FAST_ROM')
            if np.any(abs(end_v)>self.spec.task_joint_velocity_limit_rad_s): self.fail('FAST_VELOCITY')
            if np.any(abs(a)>self.spec.task_joint_acceleration_limit_rad_s2): self.fail('FAST_ACCELERATION')
            for w in (measured,predicted):
                if np.linalg.norm(w[:3])>self.config['cuff_force_limit_n']: self.fail('FAST_FORCE')
                if np.linalg.norm(w[3:])>self.config['cuff_moment_limit_nm']: self.fail('FAST_MOMENT')
        self.writer(command)
        row['written'] = True

    def physical(self):
        p, d = self.plant, self.plant.data
        z = d.geom_xmat[self.ids, 8]
        gaps = (d.geom_xpos[self.ids,2] - d.geom_xpos[p.bed_geom_id,2]
                - self.size[:,1]*abs(z) - self.size[:,0]*np.where(
                    self.capsules,1.,np.sqrt(np.maximum(0.,1.-z*z))))
        w = p._interface_value.human_wrench_world
        q = d.qpos[p.human_qpos_indices]
        v, a = d.qvel[p.human_dof_indices], d.qacc[p.human_dof_indices]
        robot = d.qpos[p.robot_qpos_indices]
        rv = d.qvel[p.robot_dof_indices]
        ctrl = d.ctrl[p.actuator_ids]
        row=np.empty(37)
        row[0]=d.time
        row[1]=self.wall.active_receipt_index
        row[2:7]=gaps
        row[7:13]=ctrl
        row[13:19]=robot
        row[19:25]=rv
        row[25:27]=q
        row[27:29]=v
        row[29:31]=a
        row[31:]=w
        self.native.append(row)
        limits = p.model.jnt_range[p.robot_joint_ids]
        if not np.isfinite(self.native[-1]).all(): self.fail('NONFINITE_NATIVE')
        if min(gaps)<0: self.fail('NATIVE_PHYSICAL_CLEARANCE')
        if p._unintended_contact_pairs(): self.fail('NATIVE_CONTACT')
        if d.eq_active[p.weld_id]: self.fail('WELD_ACTIVE')
        if np.any(q < p.human.q_min_rad) or np.any(q > p.human.q_max_rad): self.fail('NATIVE_ROM')
        if np.any(abs(v)>self.spec.task_joint_velocity_limit_rad_s): self.fail('NATIVE_HUMAN_VELOCITY')
        if np.any(abs(a)>self.spec.task_joint_acceleration_limit_rad_s2): self.fail('NATIVE_HUMAN_ACCELERATION')
        if np.any(abs(rv)>rt.CR12_VELOCITY_LIMITS_RAD_S) or np.any(robot < limits[:,0]) or np.any(robot > limits[:,1]): self.fail('NATIVE_ROBOT_LIMIT')
        if np.any(abs(ctrl)>p.torque_limits_nm): self.fail('NATIVE_TORQUE')
        if np.linalg.norm(w[:3])>self.config['cuff_force_limit_n']: self.fail('NATIVE_FORCE')
        if np.linalg.norm(w[3:])>self.config['cuff_moment_limit_nm']: self.fail('NATIVE_MOMENT')

    def checked_step(self):
        r = self.wall.applied_commands[self.wall.active_receipt_index]
        if (self.tx.revoked or not r['applied'] or r.get('supervisor_mode') != 'TRACK'
                or r['native_steps'] >= self.wall.sensor_steps or not self.fast
                or r['receipt_index'] != self.fast[-1]['predecessor']+1
                or not self.fast[-1].get('written') or r['start_physics_s'] != self.fast[-1]['time']
                or not np.array_equal(r['command_torque_nm'], self.fast[-1]['torque'])
                or not np.array_equal(r['command_torque_nm'], self.plant.last_joint_torque)):
            self.fail('NATIVE_WATCHDOG')
        self.step()
        self.physical()
        if self.wall.limit_violations:
            self.fail(self.wall.limit_violations[0]['reason'])

