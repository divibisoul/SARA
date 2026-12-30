# Reconciliação cumulativa — CC–RO, SARA, Mesh
Base operacional candidata: SARA #56 b42ea1e78953886b6329d773f3cda61aaf49a347.
Origem adicional: SARA #53 c90c5bc18e8ef83ebe0a22af3aa94fcfa6c78de0, base comum bad23bf1a3d7585d91573a584454f1683e5d2cfe.
Os conflitos em bootstrap, catálogo de operações e controlador HTTP foram resolvidos preservando ambos os contratos; não houve merge de branches nem substituição do ledger.

* Fundamento: CC–RO conserva autoridade semântica; SARA possui integração operacional, continuidade e proveniência; N01 medeia o Mesh. Nenhum domínio recebe novo ID nativo.
* Princípio: distinguir o sentido da relação, o transporte e a manifestação. A relação é recíproca, mas uma resposta não comprova iniciativa inversa.
* Lei: proveniência, integridade de trace, versão, correlação e posse do mecanismo são invariantes. Validação de transição/reabertura não é mutação ou persistência epistemológica.
* Regra: usar o adaptador existente, com gate no RGO e loop regenerativo, mantendo continuidade e Vagus. Manter recusas explícitas, autenticação e correlação.
* Fruto: quatro operações do contrato, chamadas pelo N01 (adaptador dono local), N02–N06 (clientes Mesh autenticados) e N07 (operação nativa via Mesh/N01) no laboratório. 28 chamadas bem-sucedidas; fonte real do CCRO permanece pin 9f28288c71d69919d7edd0ccb79f1dff914ec69f.
* Limite: #54 5b6df82f3fde4f1658972bf0fed42d60a44296a9 contém evolução de contrato e precisa de migração própria. Validador isolado do modelo #54 retornou válido; instalação VCS exata em ambiente isolado não concluiu. Não substituir o pin ou declarar a matriz de 27 posições em execução.
* Retorno/autoimunidade: regressão exige presença simultânea dos contratos de continuidade e CC–RO, preservando testes de ambos. Ausência de evidência operacional de CC–RO→núcleos é lacuna, não negada. A futura iniciativa reversa necessita identidade mediada, autorização, tarefa, resultado, observação e causalidade independente.
* Reversão: desabilitar candidato ou reverter seu commit, mantendo PRs #53 e #56, sem alterar main. Sem novos custos, sem implantação.
