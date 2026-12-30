# SARA — porta da constituição CC–RO (candidato)
Genealogia: SARA #62 (federação 270), CCRO #55/#56 e camada de núcleos aninhados posterior. O proprietário da constituição é CC–RO; a SARA utiliza o contrato na porta de validação, sem criar segunda matriz, motor de aprendizado ou armazenamento paralelo.

## F/P/L/R e provas
| Fundamento | Princípio | Lei/invariante | Regra/mecanismo | Escopo |
|---|---|---|---|---|
| [PEP 610 / origem de instalação](https://peps.python.org/pep-0610/), [estrutura direct URL](https://packaging.python.org/en/latest/specifications/direct-url-data-structure/) | identidade e proveniência verificáveis | commit Git e arquivo wheel são identidades distintas; não fingir um pelo outro | dependência Git imutável no pyproject; alternativa offline estritamente allowlist de hash SHA-256 do wheel comprovado e RECORD do pacote instalado, confirmar módulo importado do mesmo diretório; rejeitar divergências | laboratório por wheel real, nunca inventar vcs_info; Git continua caminho principal |
| FED-E2E, grafo versionado | a constituição é fonte e a execução devolve prova | validade estrutural, semantic execution e execução física são estados distintos | no mesmo CCRODomainAdapter, rodar validador do core e da matriz antes de aprovar; hash e campos limitados da prova retornam na operação existente sara.ccro.validate | teste de contrato/integração, não toda semântica |
| F1.E/M e R3.1/R3.2 | relações aninhadas e retorno por fundamento | avaliação finita; identidades distintas, reciprocidade e fato preservado | executar fixture lógica de 3 níveis via função canônica de criação, expansão, validação e busca, sem aplicar revisão persistente nem criar agentes fictícios | visita 18 identidades e 9 pares, retorno de folha ao todo, fronteira vazia e snapshot intacto; correrá em preflight, não operação real de agente |
| FED-CAUSAL/TRACE | manter resultado e sua genealogia | causalidade não apaga fato ou versão; hash não prova semântica | reutilizar SARA DecisionTrace e ProvenanceTracker, correlacionar e registrar novos hashes, sem segundo ledger | teste de integridade e porta preflight, mutação epistemológica falsa proibida |

## Duas origens do pacote
A tentativa de instalação VCS local #56 entrou em falha repetitiva do processo de clone e foi abandonada. O wheel foi reconstruído pelo candidato canônico, hash verificado independentemente, instalado por pip em ambiente isolado, com PEP610 real. commit_pin_state permanece UNVERIFIED para wheel (sem commit VCS instalado), artifact_pin_state=MATCH somente para SHA allowlisted, dependency_pin_valid exige RECORD íntegro e origem verificada. Não editar direct_url.json manualmente. O SHA Git esperado e o SHA do artefato têm relação publicada no repositório; não equivalem a verificação de todos blobs fonte por SARA.

Não substituir o protocolo Mesh, Event Bus ou Vagus. O objeto de validação local não constitui um novo agente. Rastreabilidade e reciprocidade das redes seguem a prova conjunta específica.

Reversão: restaurar o candidato anterior e seu pin; sem alterar main/merge/produção/banco ou custos.

Pin final: CCRO [PR #57](https://github.com/divibisoul/campo-da-compreensao-regra-de-ouro/pull/57), commit 46b5dcf8e64b6a5bc1203b35d51d6e3e18e81837, tree 9af337714ee3a0131f0a443385a3d304b3da3ede, wheel SHA256 ecfe9fde5011a96ab07563dcb19a7e0ab1df1bd705a4c14738469a869e2755d6. Candidato com 502 testes e dois schemas aprovados; nenhuma mesclagem. O gate recusou propositalmente este wheel enquanto #56 permanecia como pin, mesmo com a prova lógica válida — integridade não pode ser substituída por aparência de sucesso.
