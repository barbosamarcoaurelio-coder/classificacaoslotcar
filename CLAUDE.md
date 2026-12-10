# GT Racing Slot Car (classificação de campeonatos)

## O que é
Site/PWA mobile-first (uso principal no iPhone/Safari) para registrar resultados e gerar a classificação dos campeonatos de slot car da GT Racing. No ar em https://classificacaoslotcar.onrender.com (Render, deploy automático a cada push na main). Dono não é desenvolvedor: respostas diretas, passo a passo.

## Repositório e pasta
- Repositório: github.com/barbosamarcoaurelio-coder/classificacaoslotcar
- Pasta local: Documentos/Meus Projetos/Classificação GT Racing
- Stack: Python + FastAPI (app/main.py; módulos auth, blog_importer, db, ranking, scoring), front em static/
- Dados: Postgres em produção via DATABASE_URL (Render); sem DATABASE_URL usa SQLite local (slotcar.db). Carga inicial em dados-iniciais-slot-car.json
- Deploy: render.yaml (web service Python, uvicorn). Segredos (APP_SECRET_KEY, DATABASE_URL) só nas variáveis da Render
- Testes: test_acceptance.py, test_blog_importer.py, test_manual_stage.py, test_ranking.py (pytest)

## Regras do campeonato (configuráveis por campeonato)
- Categorias: Fórmula Magneto (GT1, GT2), Gran Turismo (GT1, GT2, GT3), Brushless (sem subdivisão, todos juntos), Grupo C
- A subdivisão do piloto muda conforme o campeonato (ex.: GT1 na Fórmula, GT2 no Gran Turismo)
- Pontuação editável (padrão 30/28/26/25/24...); "N" = não correu, vale 0
- Descartes (piores resultados) e última etapa com pontos em dobro
- Classificação com e sem descarte; desempate pelo total sem descarte
- Quantos sobem e descem por subdivisão ficam no cadastro do campeonato (ex.: 3 primeiros sobem, 3 últimos descem)
- Campeonatos 2026: Gran Turismo Magneto (8 etapas, 2 descartes, quintas, cortes GT1 5,9s / GT2 6,1s / GT3 6,2s, última etapa 03/12); V Fórmula Magneto (6 etapas, 1 descarte, termina 15/12); Brushless (IV e V GT PRÓ, Copas dos Campeões) com regras provisórias, ver README
- Magneto Livre Playoff 2026/27 (extraoficial, fora do ranking): categoria "Magneto Livre" com GT1 (corte 6,0s) e GT2 (corte 6,2s); 6 primeiros de cada subdivisão vão para a final. 5 etapas: 4 corridas (10/12/2026, 17/12/2026, 07/01/2027, 14/01/2027) e a grande final em 21/01/2027 como 5ª etapa, somando pontos; sem descarte e sem dobro. Pilotos distribuídos pela subdivisão no Gran Turismo (GT1 → GT1; GT2/GT3 → GT2; sem GT, usa a Fórmula). Migrações únicas em app/db.py (apply_data_migrations)

## Importação Brushless
- A carga inicial cobre resultados publicados de 01/08/2026 a 18/11/2026: Copas dos Campeões 5500KV e 9000KV, IV GT PRÓ Brushless 5500KV e V GT PRÓ Brushless 5500KV.
- Todos os resultados Brushless são importados para a subdivisão GT1. Não existem corte, acesso ou rebaixamento nesses campeonatos.
- Nas Copas dos Campeões, a final agrupa a ordem dos grupos originais GT1, GT2 e GT3 em uma única classificação GT1. Semifinais, duplicatas, treinos e warm-ups não pontuam.
- O IV GT PRÓ tem 7 etapas, nenhum descarte e última etapa em dobro. O V GT PRÓ tem 6 etapas, 1 descarte e última etapa em dobro. As regras continuam provisórias até confirmação administrativa.
- A primeira etapa do IV usa os resultados da publicação “1ª / 2ª Etapa”, atribuída administrativamente à data 02/09/2026. O título e a data originais da fonte ficam registrados na auditoria.
- Campeonatos com regras provisórias devem iniciar com `regras_confirmadas=false` e `incluir_ranking=false`. Não ativar o ranking antes da conferência administrativa.

## Funções existentes (não quebrar)
- Tela inicial "Classif." (Classificação Geral) com seletor de campeonato e subdivisão
- Visual GT Racing: preto, vermelho e amarelo; 3 primeiros com as cores da bandeira da Alemanha; últimas posições em vermelho; coluna Total com fundo preto
- Importação do resultado pelo link do post do blog, com reconhecimento por apelidos, guardando o link como fonte para auditoria
- Piloto novo é cadastrado sozinho e entra com as etapas anteriores zeradas
- Lançamento manual de UMA subdivisão por vez direto da Classificação (ordem de chegada por toque), para a premiação sair antes do post do blog (no ar)
- Auditoria das alterações de cada etapa
- Exportar imagem PNG da classificação por subdivisão (compartilhar no WhatsApp ou salvar no rolo da câmera)
- Aba Ranking (Fórmula 1, Magneto, Brushless)
- Login de administrador e backup (Categorias → Backup)

## Decisões
- Leitura do resultado por foto com IA foi descartada (exigiria API paga): usar o lançamento manual.

## Contexto comercial
- A Academia do Autorama (academiadoautorama.com.br) mostrou interesse num sistema parecido. Se fechar, será um projeto separado, com arquitetura semelhante à do MAB Training Beta (API na Render + Postgres no Neon + contas e convites). O código continua do Marco: o cliente recebe só a licença de uso.

## Regras para toda alteração
1. Antes de mexer, rodar git remote -v e confirmar que o origin termina em classificacaoslotcar.git.
2. Antes de mudanças em resultados ou pilotos, lembrar o dono de baixar o backup.
3. Não quebrar a importação do blog, a auditoria nem a exportação de imagem; rodar os testes antes do commit.
4. Commit com o e-mail noreply do GitHub, push para origin main (o deploy sai sozinho).
5. Nunca colocar chaves ou senhas no código.

## Modelo (LLM) recomendado
- Sonnet (padrão): executar o que já está definido (telas, ajustes, textos, pequenas correções).
- Opus: planejar, arquitetura, bugs difíceis, banco de dados, sincronização e segurança.
- Fable: só de vez em quando, para o que o Opus não resolver ou para revisão geral antes de publicar nas lojas.
- Antes de começar uma tarefa, se o modelo ativo não for o mais adequado, avisar o dono qual usar.
