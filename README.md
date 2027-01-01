# Notas em Português

Notas de atualização do Home Assistant traduzidas para português **dentro da própria janela de atualização**, usando o AI Task que você já tem.

> Já existe quem traduza por notificação, o ótimo [changelog-traduction](https://github.com/cyclope205/changelog-traduction). A diferença aqui é o lugar: a tradução aparece no diálogo.

Versão 0.2.0. Testada com AI Task falso e GitHub falso no core 2026.12.4 e 2027.1.0b0. A janela foi vista na tela, com tradução pelo Google Gemini, nas versões 0.1.0 e 0.2.0; a busca de notas no GitHub (alcance maior) ainda não foi vista na tela de dentro do Home Assistant. As mudanças de cada versão estão no [CHANGELOG](CHANGELOG.md).

## O que faz

- Traduz quando o usuário com idioma português abre a janela de atualização. Outros idiomas continuam iguais.
- Mostra "Traduzido automaticamente, pode conter erros", a tradução e o original recolhido no fim.
- Guarda as traduções, então cada nota é traduzida uma vez só.
- Opção "traduzir antes" (o que falhar é tentado de novo de hora em hora, até 3 vezes por versão), limite diário de chamadas, três sensores de diagnóstico e a ação `notas_ptbr.limpar_traducoes`.
- Qualquer falha mostra o original. Se demorar mais de 20 segundos, mostra o original e termina em segundo plano.

## Alcance: de onde vêm as notas

Muitas atualizações só têm um link. Na instalação e em **Configurar** você escolhe:

| Opção | O que traduz | O que sai da casa além do AI Task |
|---|---|---|
| Só o que o Home Assistant entrega (padrão) | As notas que já aparecem na janela | Nada. A integração não faz pedido à internet |
| Também Core, Supervisor e Sistema operacional | Acrescenta as notas desses três, baixadas de repositórios `home-assistant/*` | O GitHub vê o IP da casa e a versão consultada |
| Toda atualização com release no GitHub | Acrescenta as de qualquer entidade cujo link seja uma release do GitHub | O GitHub vê o IP da casa, a versão consultada e quais projetos você usa |

Quem vem da 0.1.0 continua na primeira opção.

- As notas só são baixadas quando alguém em português abre a janela ou, com "traduzir antes", quando a atualização aparece.
- Antes de traduzir saem autores, números de PR, atualizações de dependências, imagens e HTML.
- Várias versões puladas são juntadas. Passando de cerca de 28 mil caracteres, a janela avisa que o restante está no link.
- Na versão `.0` do Core, a release só aponta o blog: são mostradas apenas as mudanças incompatíveis, com o crédito e o link para o post.
- Sem token, o GitHub aceita 60 pedidos por hora por IP. Ao bater no limite, a busca espera e a janela mostra o de antes.
- Quem pula muitas versões recebe as das três primeiras páginas de releases (até 90); o aviso diz que o restante está no link.
- Em "Toda atualização com release no GitHub", um aparelho MQTT escolhe o link que publica. Um aparelho com defeito ou mal-intencionado, trocando o link ou a versão, pode esgotar o limite de 60 pedidos por hora do IP da casa, que outros programas sem token também usam.

## O que não cobre

- Atualizações cujo link não é uma release do GitHub (por exemplo, páginas de changelog do fabricante): ficam com o resumo curto.
- Outros idiomas além do português do Brasil.

## Instalar

Precisa do Home Assistant 2026.12.4 ou mais novo e de uma integração de IA com AI Task, de um provedor na nuvem ou de um modelo local.

1. No Marketplace, que já vem no Home Assistant, clique em **Adicionar a partir de link**, cole `https://github.com/dougbaptista/ha-notas-ptbr` e baixe. Na primeira vez ele pede para conectar a sua conta do GitHub. Ou copie `custom_components/notas_ptbr` para a pasta `custom_components` da sua configuração.
2. Reinicie o Home Assistant.
3. Em Configurações > Dispositivos e serviços > Adicionar integração, escolha **Notas em Português** e a entidade AI Task.

## Privacidade e segurança

- Da sua casa, vai para o provedor do AI Task **somente o texto da nota**, junto com a instrução de tradução. A nota pode citar nomes públicos de quem contribuiu com o software, e o provedor fica sabendo quais itens a casa atualiza. Com "traduzir antes" ligado, o envio acontece sem ninguém abrir a janela. Planos gratuitos de alguns provedores usam o conteúdo para melhorar os produtos. Com modelo local, o texto não sai da rede, mas o campo Alcance pode consultar o GitHub.
- Com o alcance padrão, a integração não faz nenhum pedido à internet. Nos outros dois, só HTTPS para `api.github.com` e `raw.githubusercontent.com`, sem token, sem cookie, sem seguir redirecionamento, com prazo e teto de tamanho. O pedido leva o nome `notas_ptbr`, o repositório e a versão oferecida. A URL informada pela entidade nunca é acessada: dono, repositório e versão são conferidos e o endereço é montado pela integração.
- O GitHub vê o repositório e a versão consultada, o que mostra o que a casa usa. Quem não quer isso fica no alcance padrão.
- O log não recebe URL, repositório nem mensagem de erro com dados da casa.
- Imagens do que foi baixado são removidas, mas links `https` continuam; abrir um deles leva ao site indicado.
- A integração não guarda chave de API. As traduções ficam em `.storage` (até 600 notas e blocos ou 2 MB) e são apagadas pela ação de limpar ou ao remover a integração. As notas baixadas ficam só na memória, até reiniciar.
- A nota é texto de terceiros: o modelo é chamado sem ferramentas e a resposta é descartada se trouxer link, imagem ou HTML que não existia, mudar código ou comando, perder aviso, título, item ou número de issue, ou parecer resumida.
- A conferência é automática, mas não garante o sentido do texto. Em mudança incompatível, leia o original.

## Compatibilidade

A integração envolve o comando websocket `update/release_notes`, que não é uma API oficial. Se o Home Assistant mudar esse comando, ela não altera nada e abre um aviso em **Reparos**.

Com o alcance maior, as entidades `update.*` que só têm link passam a declarar o recurso de notas de atualização: em memória, a classe da entidade é trocada por uma subclasse dela. Isso também não é API oficial. Ao mudar o alcance, desativar ou remover a integração, tudo volta ao que era. Para outros idiomas, essas entidades continuam mostrando o resumo de antes, sem busca.

## Testar

Precisa de Docker:

```sh
sh scripts/testar.sh 2026.12.4
sh scripts/testar.sh beta
```

Os testes sobem um Home Assistant de verdade em uma pasta temporária, dentro da imagem oficial, com AI Task e aparelho falsos.

Para ver a janela na tela, há um Home Assistant de teste em [tests/ha_teste](tests/ha_teste/README.md). Os prints estão em [docs/prints](docs/prints).

## Crédito

Criada por Douglas, do canal Doug Smart Home. Forks e cópias são bem-vindos e **devem manter o crédito**: preserve o arquivo [NOTICE](NOTICE) e o link para o repositório original, como pede a licença.

## Licença

[Apache 2.0](LICENSE).

## Repositório e configuração

- Categoria: pessoal
- Repositório: `dougbaptista/ha-notas-ptbr` (público)
- Não há variáveis de ambiente.
