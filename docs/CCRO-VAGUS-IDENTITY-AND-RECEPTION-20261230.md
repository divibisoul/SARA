# CC–RO × Nervo Vago: integridade da recepção, fruto e retorno

## Identidade, genealogia e escopo
- Autoridade: implementação existente `VagusNerveBus` na SARA, sem nova instância, segundo ledger ou transporte concorrente.
- Predecessor remoto: SARA PR #54, commit `08dd9b7276c88ccc418f87ce05b8397d7c1b8c57`, árvore `b110529a2fc766f0a801d0b7067ec726b368748f`. A cópia local de testes foi verificada byte a byte via a mesma árvore Git (commit local fd628b9f184c0b1d2960f907b01c978b93a79fec).
- Recuperação cumulativa: mudança de isolamento já desenvolvida na linha local Autogenesis `f594af2193f043c4fab15f5438c576d78730c3be` (somente Vagus; fonte preservada). A nova correção de aliases e auditoria de identidade é aditiva. Não afirma que a outra linha foi fundida.
- Fonte conceitual: Matriz e máquina de aprendizado como faces recíprocas; CC–RO como gramática transversal. O receptor e o propagador mantêm identidade, relação e fruto em cada escala.

## Cadeias F/P/L/R → mecanismos → prova

| Fundamento | Princípio | Lei/invariante local | Regra situada | Mecanismo e teste |
| --- | --- | --- | --- | --- |
| Identidade da manifestação | Reciprocidade sem apropriação da identidade | Nenhum consumidor ou produtor altera retrospectivamente o registro aceito | Entregar e retornar cópias independentes, inclusive de estruturas aninhadas | Isolamento de entrada, despacho, retorno, replay e inventário; testes sync/async/registros |
| Continuidade das relações | Compatibilidade sem fragmentar autoridade | Os aliases devem executar as mesmas condições de recepção | Reusar a API canônica, com os mesmos defaults | Aliases delegam a publish; regressão para parâmetros opcionais |
| Causalidade e proveniência | Acolhimento com discernimento | Identidade de evento = origem + ID; repetição não equivale automaticamente a efeito único | Distinguir conteúdo repetido, conflito e dados não avaliáveis, sem excluir histórico nem autorizar ação | Auditoria read-only de janela explicitamente limitada; testes de colisão, origem distinta, cobertura parcial, entrada legada inválida |
| Autoimunidade da própria auditoria | Evidência proporcional à observabilidade | Ausência de conflito observado não prova ausência global nem entrega | Declarar escopo, quantidade examinada, truncamento, dados indeterminados e ausência de atestado de entrega | Resultado anexado à auditoria estrutural existente, sem promover o estado semântico de publicação |

## Unidade dual-triúna e retorno
Brahmā–Sarasvatī (gerar e articular): o evento recebido conserva identidade, causa, contexto, conteúdo e proveniência; o auditor distingue o que efetivamente observa. Viṣṇu–Lakṣmī (sustentar e nutrir): registro, consumidores e consulta recebem instantâneos independentes, preservando a genealogia. Śiva–Śakti (transformar e manifestar): regressões verificadas convertem a falha em proteção e o relato de conflito volta ao CC–RO para investigação. Os modos coexistem no processo, não são responsáveis exclusivos nem um pipeline fixo. A mesma regra aplica-se à própria auditoria, que deve conservar evidências, limites e possibilidade de reabertura.

## Referências técnicas
- CloudEvents 1.0: identidade do evento por source + id (https://github.com/cloudevents/spec/blob/v1.0.2/cloudevents/spec.md).
- NATS JetStream: persistência, reentrega, deduplicação limitada por janela e consumo com ACK (https://docs.nats.io/concepts/jetstream). Candidato à etapa de transporte durável, não implantado aqui.
- Transactional outbox: vínculo transacional entre alteração de estado e evento (https://debezium.io/documentation/reference/transformations/outbox-event-router.html). Candidato sem exigir instalação de Debezium.
- Contexto causal distribuído: https://opentelemetry.io/docs/concepts/context-propagation/ .

## Prova e limites
A prova é local, no código real da SARA: falhas observadas nos testes de mutabilidade, aliases e auditoria ausente; contratos e testes existentes preservados. O novo auditor usa uma janela de 1–1024 eventos, limita avaliação JSON por profundidade, nós e bytes e não retorna cargas úteis. Casos sem representação JSON inequívoca permanecem indeterminados. A auditoria não deduplica, não reexecuta, não faz ACK, não autoriza promoção, não certifica entrega nem altera o histórico. Uma janela parcial nunca constitui prova global. As métricas de identidade se baseiam apenas no histórico atual do processo.

A recuperação da camada NATS possui prova local histórica restrita de recebimento, ACK, deduplicação dentro da janela e reinício do broker; isso NÃO constitui entrega durável do estado semântico ao consumidor, nem publicação transacional SARA→outbox, nem federação universal. Próximas dependências: confirmar linhagens N01/N02/N07, tratar falhas de consumidores e ACKs não atestados, definir persistência/replay com a autoridade SARA existente, avaliar outbox e NATS por testes reais de interrupção, configurar escopos e autorização, e provar ida/retorno com Matriz e máquina de aprendizado. Nenhuma API paga.

Rollback: reverter apenas o commit desta candidata, mantendo a PR ancestral, as fontes e provas. Reabertura: conflito detectado, nova fonte/versão, perda de evidência, falha de consumidor, regressão de contrato ou nova escala pertinente. Nenhuma alteração direta na main ou execução de produção.
