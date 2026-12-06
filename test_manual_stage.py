import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app, require_admin
from test_ranking import championship


class ManualStageTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.environment = patch.dict(os.environ, {
            "DB_PATH": str(Path(self.directory.name) / "test.db"), "DATABASE_URL": "",
        })
        self.environment.start()
        app.dependency_overrides[require_admin] = lambda: {"is_admin": True, "email": "admin@example.test"}
        self.client = TestClient(app)
        self.client.__enter__()
        response = self.client.post("/api/championships", json=championship(
            nome="Teste manual", categoria="Categoria teste", etapas=3, descartes=1,
            tabela_pontuacao="Padrão GT Racing",
            subdivisoes=[{"subdivisao": "GT1"}, {"subdivisao": "GT2"}, {"subdivisao": "GT3"}],
        ))
        response.raise_for_status()
        self.camp_id = response.json()["id"]

    def tearDown(self):
        self.client.__exit__(None, None, None)
        app.dependency_overrides.clear()
        self.environment.stop()
        self.directory.cleanup()

    def save(self, etapa, sub, ordem, **options):
        return self.client.post("/api/stages/save-results", json={
            "championship_id": self.camp_id, "etapa": etapa, "data": "2026-08-04",
            "resultados_por_subdivisao": {sub: ordem}, **options,
        })

    def create_pilot(self, name):
        return self.client.post("/api/pilots/manual", json={
            "nome": name, "provas": [{"categoria": "Categoria teste", "subdivisao": "GT3"}],
        })

    def test_manual_final_preserves_other_divisions_and_scores_absences(self):
        self.save(1, "GT3", ["Anterior"]).raise_for_status()
        self.save(2, "GT3", ["Anterior"]).raise_for_status()
        self.save(3, "GT1", ["Outro"]).raise_for_status()
        self.create_pilot("Piloto Novo").raise_for_status()
        self.assertEqual(self.create_pilot("piloto novo").status_code, 409)
        self.save(3, "GT3", ["Piloto Novo", "Anterior"], origem="manual",
                  lancamento_manual=True, pilotos_novos=["Piloto Novo"]).raise_for_status()
        classification = self.client.get(f"/api/classification/{self.camp_id}/GT3").json()
        new = next(row for row in classification["classificacao"] if row["piloto"] == "Piloto Novo")
        self.assertEqual([new["etapas"][str(i)]["pontos"] for i in (1, 2, 3)], [0, 0, 60])
        self.assertEqual(new["total_com_descarte"], 60)
        camp = next(c for c in self.client.get("/api/data").json()["championships"] if c["id"] == self.camp_id)
        self.assertEqual(camp["resultados"]["GT1"][0]["ordem_de_chegada"], ["Outro"])
        audit = self.client.get(f"/api/stages/audit/{self.camp_id}/3").json()
        self.assertEqual(audit["usuario"], "admin@example.test")
        self.assertEqual(audit["pilotos_cadastrados"], ["Piloto Novo"])
        self.assertEqual(audit["ordem_de_chegada"]["GT3"], ["Piloto Novo", "Anterior"])
        self.assertEqual(len(audit["historico"]), 1)
        self.assertEqual(self.save(3, "GT3", ["Piloto Novo"], lancamento_manual=True).status_code, 409)
        self.assertEqual(self.save(3, "GT3", ["Piloto Novo"], lancamento_manual=True,
                                   substituir_existentes=True, resultado_conferido=["Antigo"]).status_code, 409)
        self.assertEqual(self.save(3, "GT2", ["Outro"], lancamento_manual=True).status_code, 409)
        self.assertEqual(self.save(3, "GT4", ["Piloto Novo"], lancamento_manual=True).status_code, 422)

    def test_blog_requires_explicit_current_decision_and_recognizes_manual_name(self):
        self.create_pilot("José Novo").raise_for_status()
        self.save(1, "GT3", ["José Novo"], lancamento_manual=True).raise_for_status()
        parsed = self.client.post("/api/blog/fetch-and-parse", json={
            "championship_id": self.camp_id, "raw_text": "GT3\n1 Jose Novo 200.00",
        })
        parsed.raise_for_status()
        self.assertEqual(parsed.json()["subdivisoes"]["GT3"][0]["piloto"], "José Novo")
        options = {"origem": "blog", "substituir_existentes": True}
        self.assertEqual(self.save(1, "GT3", ["José Novo"], **options).status_code, 409)
        options.update(decisoes_manuais={"GT3": "manter"},
                       resultados_manuais_conferidos={"GT3": ["José Novo"]})
        self.save(1, "GT3", ["José Novo"], **options).raise_for_status()
        camp = next(c for c in self.client.get("/api/data").json()["championships"] if c["id"] == self.camp_id)
        self.assertEqual(camp["resultados"]["GT3"][0]["origem"], "manual")
        options["decisoes_manuais"]["GT3"] = "substituir"
        self.save(1, "GT3", ["José Novo"], **options).raise_for_status()
        audit = self.client.get(f"/api/stages/audit/{self.camp_id}/1").json()
        self.assertEqual(audit["decisoes_manuais"]["GT3"], "substituir")
        self.assertEqual(audit["historico"][-1]["decisoes_manuais"]["GT3"], "manter")
        camp = next(c for c in self.client.get("/api/data").json()["championships"] if c["id"] == self.camp_id)
        self.assertEqual(camp["resultados"]["GT3"][0]["origem"], "blog")

    def test_delete_result_removes_only_one_division_and_keeps_audit(self):
        self.save(2, "GT1", ["A", "B"]).raise_for_status()
        self.save(2, "GT2", ["C"]).raise_for_status()
        delete = lambda ordem: self.client.post("/api/stages/delete-result", json={
            "championship_id": self.camp_id, "etapa": 2, "subdivisao": "GT1", "resultado_conferido": ordem,
        })
        self.assertEqual(delete(["B", "A"]).status_code, 409)
        delete(["A", "B"]).raise_for_status()
        self.assertEqual(delete(["A", "B"]).status_code, 404)
        camp = next(c for c in self.client.get("/api/data").json()["championships"] if c["id"] == self.camp_id)
        self.assertFalse(any(r["etapa"] == 2 for r in camp["resultados"]["GT1"]))
        self.assertEqual(camp["resultados"]["GT2"][0]["ordem_de_chegada"], ["C"])
        audit = self.client.get(f"/api/stages/audit/{self.camp_id}/2").json()
        self.assertEqual(audit["origem"], "exclusao")
        self.assertEqual(audit["ordem_de_chegada_excluida"], ["A", "B"])
        self.assertEqual(len(audit["historico"]), 2)


if __name__ == "__main__":
    unittest.main()
