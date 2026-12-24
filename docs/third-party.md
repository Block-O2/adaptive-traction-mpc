# Sources and licensing

[Home](../README.md) · [Media index](../assets/README.md) · [Code map](../research/ihear/README.md)

## ROKAE xMate CR12

The [MuJoCo adapter](../research/ihear/phase1/core/stages/stage5_personalized_motion_learning/models/cr12_v0.xml) translates a manufacturer robot description into a MuJoCo model. It is a project adaptation. The seven unmodified STL meshes match the Git blobs in [ROKAE's xMateCR12 directory](https://github.com/RokaeRobot/rokae_ros2/tree/d6a508c38513d4c39b2f10f14275d0e26df7fb43/rokae_description/meshes/xMateCR12). See the [blob identities](../research/ihear/phase1/core/stages/stage5_personalized_motion_learning/vendor/rokae_ros2_xmatecr12/UPSTREAM.json).

The [upstream package](https://github.com/RokaeRobot/rokae_ros2/blob/d6a508c38513d4c39b2f10f14275d0e26df7fb43/rokae_description/package.xml) declares Apache 2.0. The [included license](../research/ihear/phase1/core/stages/stage5_personalized_motion_learning/vendor/rokae_ros2_xmatecr12/LICENSE) matches the [upstream license](https://github.com/RokaeRobot/rokae_ros2/blob/d6a508c38513d4c39b2f10f14275d0e26df7fb43/LICENSE). The pinned revision identifies verified mesh and license bytes. The original adapter's exact URDF revision has not been independently established.

## Earlier UR10e assets

Stage 3 uses a MuJoCo Menagerie snapshot derived from the ROS-Industrial UR description. The [complete Stage 3 vendor directory](../stages/stage3_full3d/vendor/mujoco_menagerie/universal_robots_ur10e/), [license](../stages/stage3_full3d/vendor/mujoco_menagerie/universal_robots_ur10e/LICENSE) and [provenance](../stages/stage3_full3d/vendor/PROVENANCE.md) remain together. The iHEAR runtime carries selected Stage 3 support files and notices. Use the original Stage 3 tree for its separate UR10e scene.

## Other material

The [comparison media](../assets/README.md) come from saved simulations. The [baseline actors](../research/ihear/phase1/baselines/data/checkpoints/) are study artifacts. The environment loads external software, including MuJoCo, NumPy, Ruckig and PyTorch, from the user's installation. Their distributions retain their own terms.

No repository-wide license is specified. The vendor notices apply to the identified third-party materials. Contact the project owner about permission to reuse the research code, figures, videos or weights.
