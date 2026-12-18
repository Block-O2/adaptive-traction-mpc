"""R1 deterministic local MPC. The P5 launcher installs the admission backend."""
from itertools import product
from fractions import Fraction as F

import numpy as np
from scipy.optimize import minimize

from force import wrench_batch
from isolated_worker import check_budget
from light_packet import Denied, certify, jerk_piece, schedule
from period44 import H
from r1_motion import feasible_range, jets
from terminal_room import AxisRoom, RELEASE
from normal_reference import fork_values,normal_schedule
from traction_mpc_stage5.full3d_adaptive_integration_v1 import runtime as rt

GAUSS_U, GAUSS_W = np.polynomial.legendre.leggauss(5)
GAUSS_U = (GAUSS_U + 1) / 2
GAUSS_W = GAUSS_W / 2
COST_ACCEL = np.deg2rad([75., 150.])
COST_JERK = COST_ACCEL / .050


def settled_axes(spec, goal, x, observed):
    """A held reference has identically zero derivatives, with measured arrival."""
    pos_tol = np.asarray(spec.joint_angle_completion_tolerance_rad)
    vel_tol = np.asarray(spec.joint_velocity_completion_tolerance_rad_s)
    return ((abs(x.q_rad - goal) <= pos_tol) & (x.dq_rad_s == 0)
            & (x.ddq_rad_s2 == 0) & (abs(observed[0] - goal) <= pos_tol)
            & (abs(observed[1]) <= vel_tol))


def components(z, *, x, sign, hard_accel, span, model, residual, arm):
    z = np.atleast_2d(z)
    jerk = z * sign * hard_accel / H
    points = jets(x, jerk, GAUSS_U * H)
    wrench = (wrench_batch(model, *(p.reshape(-1, 2) for p in points))
              + residual).reshape(-1, 5, 6)
    force_mean = np.linalg.norm(wrench[:, :, :3], axis=2) @ GAUSS_W
    a0 = x.ddq_rad_s2 / COST_ACCEL
    da = jerk * H / COST_ACCEL
    ra = np.mean(a0*a0 + a0*da + da*da/3, axis=1)
    rj = np.mean((jerk / COST_JERK)**2, axis=1)
    dq = H * (x.dq_rad_s + H * (x.ddq_rad_s2/2 + jerk*H/6))
    rp = np.mean(sign*dq/span, axis=1) / H / .26828
    cost = .01*ra + .02*rj - .15*rp
    if arm == 'C3':
        cost = cost + force_mean/200
    return cost, force_mean, ra, rj, rp, wrench


class LocalPolicy:
    # The frozen execution adapters still require their original packet until
    # the corresponding Writer qualifies. Experimental producers override both.
    def reference_rom(self, rom, offset):
        return np.c_[np.maximum(rom[:, 0], rom[:, 0]-offset),
                     np.minimum(rom[:, 1], rom[:, 1]-offset)]

    def admit(self, path, scheduler, belief, limits, offset, sign, source, wrench, force_mean):
        for radius in (.012, .003, .0008):
            try:
                return certify(path, scheduler, belief, limits, offset, radius, sign, source), {}
            except ValueError as err:
                if str(err) != 'offset_geometry_or_ROM' or radius == .0008:
                    raise

    def __init__(self, arm):
        if arm not in ('C2', 'C3') or H != .050:
            raise ValueError('R1 requires C2/C3 and a 50 ms window')
        self.arm = arm
        self.record = []
        self.audit = False

    def __call__(self, **kw):
        check_budget()
        result = self.decide(**kw)
        check_budget()
        return result

    def decide(self, *, x, observed, wrench, scheduler, belief, limits, offset,
               phase, task_phase, residual, source, epoch_s, task_elapsed):
        sign = phase.sign
        goal = np.asarray(phase.goal)
        spec = scheduler.spec
        span = abs(np.asarray(spec.outbound_goal_target_rad) - spec.start_return_target_rad)
        rom = np.array(spec.q_bounds_rad)
        rom[:, 0] = np.maximum(rom[:, 0], limits.rom[:, 0])
        rom[:, 1] = np.minimum(rom[:, 1], limits.rom[:, 1])
        rom = self.reference_rom(rom, offset)
        lo, hi = feasible_range(sign*x.q_rad, sign*x.dq_rad_s, sign*x.ddq_rad_s2,
                                limits.velocity, limits.acceleration,
                                np.sort(rom*sign[:, None], axis=1))
        held = settled_axes(spec, goal, x, observed)
        lo[held] = np.maximum(lo[held], 0.)
        hi[held] = np.minimum(hi[held], 0.)
        row = dict(mode='MPC', arm=self.arm, predictor='M0', phase=task_phase.value,
                   epoch=epoch_s, source=source, task_elapsed=task_elapsed, model=belief.sequence,
                   reference=[v.tolist() for v in (x.q_rad, x.dq_rad_s, x.ddq_rad_s2)],
                   observed=np.asarray(observed).tolist(), wrench=wrench.tolist(),
                   residual=residual.tolist(), offset=offset.tolist(), goal=goal.tolist(),
                   velocity=limits.velocity.tolist(), acceleration=limits.acceleration.tolist(),
                   rom=rom.tolist(), lo=lo.tolist(), hi=hi.tolist(), held=held.tolist(),
                   selected=None, normal_rest=False, rejected=[])
        self.record.append(row)

        model = belief.human_model()
        def evaluate(z):
            check_budget()
            return components(z, x=x, sign=sign, hard_accel=limits.acceleration,
                              span=span, model=model, residual=residual, arm=self.arm)

        origin=fork_values(x)
        rooms = [AxisRoom(*params) for params in zip(*origin,goal,limits.acceleration,sign,
                 spec.joint_angle_completion_tolerance_rad,lo,hi,limits.velocity,rom,held)]
        row['directed_end_acceleration'] = [
            None if (bounds:=r.released_bounds()) is None else list(map(float,bounds)) for r in rooms]
        row['kinematic_bounds'] = [lo.tolist(),hi.tolist()]
        lo, hi = np.array([r.lo for r in rooms]), np.array([r.hi for r in rooms])
        row.update(lo=lo.tolist(),hi=hi.tolist())
        if np.any(lo>hi):
            row['failure']=next(r.failure for r in rooms if r.lo>r.hi)
            raise Denied(row['failure'])
        axes = [r.axis_grid() for r in rooms]
        grid = np.array(list(product(*axes)))
        seed = grid[np.argmin(evaluate(grid)[0])]
        opt = minimize(lambda z: evaluate(z)[0][0], seed, method='L-BFGS-B',
                       bounds=list(zip(lo, hi)), options=dict(ftol=1e-13, gtol=1e-9, maxiter=18))
        check_budget()
        pool = (np.unique(np.vstack([grid, np.clip(opt.x, lo, hi)]), axis=0)
                if opt.success else grid)
        values = evaluate(pool)
        row['objective_pool'] = dict(z=pool.tolist(),J=values[0].tolist(),F_mean=values[1].tolist(),
                                     Ra=values[2].tolist(),Rj=values[3].tolist(),Rp=values[4].tolist())
        order = np.argsort(values[0], kind='stable')
        # Only a moving axis with an exact one-tick rest inside the original
        # position box qualifies. Every proposed pair still passes admission.
        rest_count=np.zeros(len(pool),dtype=int)
        for i,r in enumerate(rooms):
            if r.rest_z is not None:
                rest_count+=(pool[:,i]==r.rest_z)
        if rest_count.any():
            order=order[np.argsort(-rest_count[order],kind='stable')]
        row['release_boundary']=[r.rest_z for r in rooms]
        row.update(seed=seed.tolist(), refined=opt.x.tolist(), solver=bool(opt.success),
                   solver_message=str(opt.message), pool=len(pool))
        if self.audit:
            row.update(grid=grid.tolist(), candidates=pool.tolist(),
                       components=[v.tolist() for v in values])

        cand = rt._candidate('r1_local', task_phase, goal, np.zeros(2), spec)
        for place, ix in enumerate(order):
            check_budget()
            z = pool[ix]
            command = [r.jerk(zi) for r,zi in zip(rooms,z)]
            jerk = np.asarray(command,dtype=float)
            path = normal_schedule(origin,command,cand)
            end = path.sample(H)
            q1,v1,a1=fork_values(end)
            room = [r.sign*(float_goal-q) for r,float_goal,q in zip(rooms,map(F,goal),q1)]
            reason = None
            if np.all(end.dq_rad_s == 0) and np.all(x.dq_rad_s == 0) and not np.all(held):
                reason = 'unsettled_zero_motion'
            elif any(r.sign*(v+RELEASE*a/2)<0 for r,v,a in zip(rooms,v1,a1)):
                reason = 'release_reversal'
            elif any(d<0 and not hold for d,hold in zip(room,held)):
                reason = 'goal_overshoot'
            elif any(v*v>2*r.A*d and not hold for v,r,d,hold in zip(v1,rooms,room,held)):
                # Necessary stopping distance under the registered acceleration bound.
                reason = 'insufficient_braking_distance'
            elif any(not hold and not r.allows(j) for r,j,hold in zip(rooms,command,held)):
                reason = 'discrete_braking_distance'
            else:
                try:
                    packet, details = self.admit(path, scheduler, belief, limits, offset, sign, source,
                                                 values[-1][ix], values[1][ix])
                except ValueError as err:
                    reason = str(err)
                else:
                    row.update(details)
                    row.update(selected=jerk.tolist(), z=z.tolist(), rank=place,
                               normal_rest=bool(np.all(held) and np.all(jerk == 0)),
                               cost=float(values[0][ix]), pred=float(values[1][ix]),
                               ra=float(values[2][ix]), rj=float(values[3][ix]),
                               progress=float(values[4][ix]))
                    return packet, row
            row['rejected'].append(dict(z=z.tolist(), reason=reason))
        row['failure'] = 'NO_ADMISSIBLE_NORMAL_CANDIDATE'
        raise Denied(row['failure'])

