"""Lógica de domínio dos casos VD-01/VD-02 (inventário, gráfico por MU, descoberta)."""
from backend.config import Limits
from backend.domain.models import Measurement, Reception, Sample
from backend.domain.state import Outcome, SupervisorState


def measurement(mu_id: str, sequence: int, session: str = "boot01", **values: float) -> Measurement:
    samples = tuple(Sample(ch, v) for ch, v in values.items())
    return Measurement(mu_id, mu_id, session, sequence, None, samples)


def rx(t: float) -> Reception:
    return Reception(mono=t, wall_ms=int(t * 1000), origin="test")


def new_state(**limits) -> SupervisorState:
    return SupervisorState(Limits(**limits), {"g1-mu-001": "g1-casa-001"})


def by_id(state: SupervisorState, now: float = 0.0) -> dict:
    return {mu["mu_id"]: mu for mu in state.snapshot(now)}


def test_vd01_uma_serie_por_mu_sem_duplicar_identidade():
    state = new_state()
    for k, mu_id in enumerate(("g1-mu-001", "g1-mu-002", "g1-mu-003"), start=1):
        assert state.apply_measurement(measurement(mu_id, 1, A=10.0 * k), rx(1.0)) is Outcome.NEW_MU
    assert state.apply_measurement(measurement("g1-mu-001", 2, A=11.0), rx(1.1)) is Outcome.UPDATED
    mus = by_id(state)
    assert list(mus) == ["g1-mu-001", "g1-mu-002", "g1-mu-003"]
    assert [v for _, v in mus["g1-mu-001"]["channels"]["A"]] == [10.0, 11.0]
    assert [v for _, v in mus["g1-mu-003"]["channels"]["A"]] == [30.0]
    assert mus["g1-mu-001"]["unit"] == "A" and mus["g1-mu-001"]["quantity"] == "current_rms"


def test_vd02_mu_fora_do_catalogo_e_descoberta_com_vinculo_pendente():
    state = new_state()
    state.apply_measurement(measurement("g1-mu-001", 1, A=1.0), rx(1.0))
    state.apply_measurement(measurement("g2-mu-099", 1, A=1.0), rx(1.0))
    mus = by_id(state)
    assert mus["g1-mu-001"]["linked"] and mus["g1-mu-001"]["asset_id"] == "g1-casa-001"
    assert not mus["g2-mu-099"]["linked"] and mus["g2-mu-099"]["asset_id"] is None


def test_fase_ausente_permanece_ausente_e_zero_e_medicao_valida():
    state = new_state()
    state.apply_measurement(measurement("g1-mu-001", 1, A=0.0), rx(1.0))
    channels = by_id(state)["g1-mu-001"]["channels"]
    assert list(channels) == ["A"] and channels["A"][0][1] == 0.0


def test_repetida_ou_atrasada_nao_regride_e_sessao_nova_mantem_a_mu():
    state = new_state()
    state.apply_measurement(measurement("g1-mu-001", 5, A=1.0), rx(1.0))
    assert state.apply_measurement(measurement("g1-mu-001", 5, A=9.0), rx(1.1)) is Outcome.OUT_OF_ORDER
    assert state.apply_measurement(measurement("g1-mu-001", 4, A=9.0), rx(1.2)) is Outcome.OUT_OF_ORDER
    assert state.apply_measurement(measurement("g1-mu-001", 1, "boot02", A=2.0), rx(1.3)) is Outcome.UPDATED
    assert state.mu_count == 1
    assert [v for _, v in by_id(state)["g1-mu-001"]["channels"]["A"]] == [1.0, 2.0]


def test_limite_de_mus_e_diagnosticado_sem_criar_serie():
    state = new_state(max_mus=1)
    state.apply_measurement(measurement("g1-mu-001", 1, A=1.0), rx(1.0))
    assert state.apply_measurement(measurement("g1-mu-002", 1, A=1.0), rx(1.0)) is Outcome.CAPACITY
    assert state.mu_count == 1


def test_historico_limitado_a_janela_e_qualidade_desatualizada():
    state = new_state(history_seconds=60, state_stale_ms=2000)
    state.apply_measurement(measurement("g1-mu-001", 1, A=1.0), rx(100.0))
    state.apply_measurement(measurement("g1-mu-001", 2, A=2.0), rx(161.0))
    mu = by_id(state, now=161.5)["g1-mu-001"]
    assert [v for _, v in mu["channels"]["A"]] == [2.0]
    assert mu["quality"] == "good"
    assert by_id(state, now=164.0)["g1-mu-001"]["quality"] == "stale"


def test_delta_entrega_apenas_pontos_novos_com_revisoes_encadeadas():
    state = new_state()
    state.apply_measurement(measurement("g1-mu-001", 1, A=1.0), rx(1.0))
    start, end, mus = state.drain_delta(1.0)
    assert (start, end) == (0, 1) and mus[0]["points"] == {"A": [(1000, 1.0)]}
    state.apply_measurement(measurement("g1-mu-001", 2, A=2.0), rx(1.1))
    start, end, mus = state.drain_delta(1.1)
    assert (start, end) == (1, 2) and mus[0]["points"] == {"A": [(1100, 2.0)]}
