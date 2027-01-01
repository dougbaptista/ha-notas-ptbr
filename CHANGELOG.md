# Registro de mudanças

## 0.2.0 - não publicada

- Nova opção **Alcance**: além das notas que o Home Assistant entrega (padrão, sem acesso à internet), é possível incluir Core, Supervisor e Sistema operacional, ou toda atualização com release no GitHub.
- Notas baixadas são enxugadas (sem autores, números de PR, dependências, imagens e HTML), juntam as versões puladas e avisam quando continuam no link. Na versão `.0` do Core vêm as mudanças incompatíveis do blog.
- Cache por bloco: se um bloco falhar, os prontos não são traduzidos de novo.
- Corrigido: endereço que só existia em bloco de código podia virar link na tradução.
- Corrigido: nota grande sem linha em branco não era dividida.
- As notas já traduzidas são traduzidas de novo uma vez, porque a conferência mudou.
- `iot_class` passou a `cloud_polling`.

## 0.1.0 - 01/01/2027

Primeira versão.

- Notas de atualização em português dentro da própria janela de atualização, usando o AI Task configurado no Home Assistant.
- Original em inglês recolhido no fim da janela.
- Traduções guardadas, para cada nota ser traduzida uma vez só.
- Opção "traduzir antes", limite diário de chamadas, três sensores de diagnóstico e a ação `notas_ptbr.limpar_traducoes`.
- A resposta da IA é conferida e descartada se mudar código, link, aviso ou título. Em qualquer falha aparece o original.
- Testada no core 2026.12.4 e 2027.1.0b0 com IA falsa, e no 2027.1.0b0 com Google Gemini.
