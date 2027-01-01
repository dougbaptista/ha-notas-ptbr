# Decisões

| Data | Decisão | Motivo |
|---|---|---|
| 2027-01-01 | Projeto próprio em Python, fora da stack padrão | É uma integração do Home Assistant |
| 2027-01-01 | Envolver o comando `update/release_notes` | Única forma sem mexer no frontend; permissão e erros continuam sendo os do core |
| 2027-01-01 | Só AI Task, sem `llm_api` | A nota é texto de terceiros; o modelo não pode ter ferramentas |
| 2027-01-01 | Na dúvida, descartar a tradução | Links, HTML, código, títulos, tabelas e tamanho são conferidos em `translator.py` |
| 2027-01-01 | Testes sem pytest-homeassistant-custom-component | Ele acompanha o core com atraso (parou na 2026.10) e não importa na 2026.12; os testes sobem um Home Assistant de verdade na imagem oficial |
| 2027-01-01 | Limite diário padrão de 30 chamadas | Evita gasto inesperado; ajustável em Configurar |
| 2027-01-01 | Alcance padrão "só o que o HA entrega", também para quem vem da 0.1.0 | Buscar no GitHub revela IP e projetos; só com escolha do usuário |
| 2027-01-01 | Trocar a classe da instância por uma subclasse para acrescentar `RELEASE_NOTES` | `supported_features` pode ser propriedade, `cached_property` ou atributo; só a subclasse vale para todas e desfaz sem tocar no frontend |
| 2027-01-01 | Buscar apenas para pedido em português ou para a tradução antecipada (`ContextVar`) | Outros idiomas não mudam e não geram pedido |
| 2027-01-01 | Montar a URL a partir de dono, repositório e tag conferidos; dois domínios, sem redirecionamento | A `release_url` é dado de terceiros (SSRF) |
| 2027-01-01 | Core, Supervisor e OS reconhecidos pelo `unique_id` da integração `hassio` | A `release_url` do Core é o blog, não o GitHub |
| 2027-01-01 | Do blog, mostrar só mudanças incompatíveis, com link e crédito | O texto é do projeto Home Assistant (home-assistant.io); nada dele é copiado para o repositório |
| 2027-01-01 | Notas baixadas só em memória; falha vale 30 minutos | Menos dado guardado e respeito ao limite de 60 pedidos por hora |
| 2027-01-01 | Na saída da limpeza, cerca de código só na coluna 0 e tabela limpa célula por célula | Cerca dentro de lista ou citação e `\|` dentro de crases faziam o navegador ler diferente da limpeza; um renderizador CommonMark confere nos testes |
| 2027-01-01 | Até 3 páginas de releases, com aviso quando pode ter faltado versão | Limite de 60 pedidos por hora sem deixar a pessoa achar que viu tudo |
| 2027-01-01 | Nas notas baixadas, `<` de tag vira `‹` e `![` vira `! [` também dentro de código em linha | O renderizador do navegador (marked) nem sempre pareia as crases como a limpeza; só bloco cercado fica cru |
