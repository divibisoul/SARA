# Recuperação histórica Autogenesis: integridade do DecisionTrace

- F-AUTO-TRACE-01: identidade factual append-only; DecisionTrace existente conserva autoridade.
- P: leitores recebem cópias isoladas, não referências de escrita.
- L: índice e elo ancestral devem corresponder à sequência efetiva, além do hash de conteúdo.
- R: copiar profundamente todas as visões exportadas e verificar cada índice, elo e hash. Nunca recalcular hashes históricos para esconder alterações.

Genealogia: candidata histórica f594af2193f043c4fab15f5438c576d78730c3be, fonte Autogenesis pin 5b070d5...; reconciliação cirúrgica com SARA #69, sem copiar o arquivo histórico integral e sem importar código de terceiros. O fix não é flag opcional, pois corrige invariante de integridade. Prova in-memory red/green precedente: quatro falhas reproduzidas e corrigidas; dois hashes legítimos idênticos. Validação de pacote e efeito HTTP a executar antes de publicação. Não é prova de durabilidade distribuída nem autorização de autoalteração.
