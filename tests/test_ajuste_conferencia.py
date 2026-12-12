import pandas as pd
import app1


def test_memoria_exibe_diferenca_do_indice_publicado_e_preserva_pr_sobre_rwa():
    df = pd.DataFrame([{"Instituição": "A", "Período": "1/2026", "Índice de Basileia Total (%)": .14,
                        "Trace::Capital::Índice Basileia Publicado": .13,
                        "Trace::Capital::Patrimônio de Referência": 14., "Trace::Capital::RWA Total": 100.}])
    memoria = app1._build_memoria_calculo_curado_metrica(df, "A", ["1/2026"], "Índice de Basileia")
    assert any("1,00 p.p." in str(x) for x in memoria["Valor"])
    assert "14,00%" in str(memoria["Valor"].tolist())
