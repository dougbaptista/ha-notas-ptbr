# Decisões

| Data | Decisão | Motivo |
|---|---|---|
| 2027-01-01 | Projeto próprio em Python, fora da stack padrão | É uma integração do Home Assistant |
| 2027-01-01 | Envolver o comando `update/release_notes` | Única forma sem mexer no frontend; permissão e erros continuam sendo os do core |
| 2027-01-01 | Só AI Task, sem `llm_api` | A nota é texto de terceiros; o modelo não pode ter ferramentas |
| 2027-01-01 | Na dúvida, descartar a tradução | Links, HTML, código, títulos, tabelas e tamanho são conferidos em `translator.py` |
| 2027-01-01 | Testes sem pytest-homeassistant-custom-component | Ele acompanha o core com atraso (parou na 2026.10) e não importa na 2026.12; os testes sobem um Home Assistant de verdade na imagem oficial |
| 2027-01-01 | Limite diário padrão de 30 chamadas | Evita gasto inesperado; ajustável em Configurar |
