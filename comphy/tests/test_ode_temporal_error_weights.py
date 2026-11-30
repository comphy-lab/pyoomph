"""Temporal error weights of ODE variables follow the variable, not its position.

Regression for comphy-lab/pyoomph#24. ``ODEStorageMesh`` once weighted every ODE
unknown with the scale of the first declared variable. When a
``TemporalErrorEstimator`` weighted only a later-declared variable, the error
norm was identically zero, every step was accepted and the step grew to
``maxstep``. Upstream fixed this in 42ca8a90.
"""

import math

import pytest

from pyoomph import InitialCondition, ODEEquations, Problem, TemporalErrorEstimator
from pyoomph.expressions import cos, partial_t, var, var_and_test

END_TIME = 2.0
EXACT = {"a": math.exp(-END_TIME), "b": math.sin(10.0 * END_TIME) / 10.0}


class TwoDecoupledODEs(ODEEquations):
    """da/dt = -a with a(0)=1, and db/dt = cos(10 t) with b(0)=0."""

    def __init__(self, order):
        super().__init__()
        self.order = order

    def define_fields(self):
        self.define_ode_variable(*self.order)

    def define_residuals(self):
        a, a_test = var_and_test("a")
        b, b_test = var_and_test("b")
        self.add_residual((partial_t(a) + a) * a_test)
        self.add_residual((partial_t(b) - cos(10 * var("time"))) * b_test)


class WeightedOneVariable(Problem):
    def __init__(self, order, weighted):
        super().__init__()
        self.order = order
        self.weighted = weighted

    def define_problem(self):
        equations = TwoDecoupledODEs(self.order)
        equations += InitialCondition(a=1, b=0)
        equations += TemporalErrorEstimator(**{self.weighted: 1})
        self.add_equations(equations @ "globals")


@pytest.mark.parametrize("weighted", ["a", "b"])
@pytest.mark.parametrize("order", [("a", "b"), ("b", "a")], ids=["a_first", "b_first"])
def test_weighted_ode_variable_is_error_controlled_in_any_declaration_order(tmp_path, order, weighted):
    with WeightedOneVariable(order, weighted) as problem:
        problem.set_output_directory(str(tmp_path / "out"))
        problem.quiet()
        problem.run(END_TIME, startstep=1e-3, maxstep=0.5, temporal_error=1e-6, outstep=False)
        value = problem.get_ode("globals").get_value(weighted, as_float=True)

    # With the defect the weighted variable is uncontrolled and the step grows
    # to maxstep, giving errors of about 3e-1 (b) and 2e-2 (a) at t = 2.
    assert abs(value - EXACT[weighted]) < 1e-3
