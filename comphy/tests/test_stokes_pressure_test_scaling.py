"""Dimensional Stokes flow with default and independently named pressures."""

import numpy as np
import pytest

from pyoomph import DirichletBC, IntegralObservables, Problem
from pyoomph.equations.navier_stokes import StokesEquations
from pyoomph.expressions import div, dot, grad, var, vector
from pyoomph.expressions.units import meter, milli, pascal, second
from pyoomph.meshes.simplemeshes import RectangularQuadMesh


LENGTH = 2 * milli * meter
VELOCITY = 4 * milli * meter / second
VISCOSITY = 3 * milli * pascal * second
PRESSURE = VISCOSITY * VELOCITY / LENGTH
CHANNELS = ("lower", "upper")
TEST_FACTORS = (2, 3)


class TwoStokesChannels(Problem):
    def __init__(self, pressure_names):
        super().__init__()
        self.pressure_names = pressure_names

    def define_problem(self):
        self.set_scaling(spatial=LENGTH, velocity=VELOCITY)
        self.set_scaling(**{name: PRESSURE for name in self.pressure_names})

        for index, (domain, pressure, factor) in enumerate(
            zip(CHANNELS, self.pressure_names, TEST_FACTORS)
        ):
            offset = 2 * index * LENGTH
            self.add_mesh(
                RectangularQuadMesh(
                    name=domain, N=[3, 2], size=[2 * LENGTH, LENGTH], lower_left=[0, offset]
                )
            )
            y = (var("coordinate_y") - offset) / LENGTH
            profile = 4 * VELOCITY * y * (1 - y)
            velocity = var("velocity")
            velocity_error = (velocity - vector(profile, 0)) / VELOCITY
            pressure_gradient_error = grad(var(pressure)) * LENGTH / PRESSURE + vector(8, 0)
            equations = StokesEquations(
                mode="TH",
                dynamic_viscosity=VISCOSITY,
                pressure_name=pressure,
                pressure_test_scaling_factor=factor,
            ).with_pressure_fixation(nondim_p_value=0)
            equations += DirichletBC(velocity_x=profile, velocity_y=0) @ ["left", "right"]
            equations += DirichletBC(velocity_x=0, velocity_y=0) @ ["bottom", "top"]
            equations += IntegralObservables(
                mean_velocity=var("velocity_x") / VELOCITY,
                velocity_error_sq=dot(velocity_error, velocity_error),
                pressure_gradient_error_sq=dot(pressure_gradient_error, pressure_gradient_error),
                divergence_sq=(div(velocity) * LENGTH / VELOCITY) ** 2,
            )
            self.add_equations(equations @ domain)


@pytest.mark.parametrize(
    "pressure_names",
    [("pressure", "pressure"), ("pressure_lower", "pressure_upper")],
    ids=["default-pressure", "distinct-pressure-names"],
)
def test_dimensional_stokes_pressure_test_scaling(tmp_path, pressure_names):
    with TwoStokesChannels(pressure_names) as problem:
        problem.set_output_directory(str(tmp_path / "out"))
        problem.set_linear_solver("superlu")
        problem.solve()

        assert np.linalg.norm(problem.get_residuals(), ord=np.inf) < 1e-10
        for domain, pressure, factor in zip(CHANNELS, pressure_names, TEST_FACTORS):
            mesh = problem.get_mesh(domain)
            scale = mesh.get_code_gen().get_scaling(pressure, testscale=True)
            assert float(scale * VELOCITY / LENGTH) == pytest.approx(factor)

            area = 2 * LENGTH**2
            assert float(mesh.evaluate_observable("mean_velocity") / area) == pytest.approx(2 / 3)
            for name in ("velocity_error_sq", "pressure_gradient_error_sq", "divergence_sq"):
                # Each nondimensional RMS error must be below 1e-5.
                error_sq = float(mesh.evaluate_observable(name) / area)
                assert error_sq == pytest.approx(0, abs=1e-10), (domain, name, error_sq)
