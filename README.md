# Notas em Português

Notas de atualização do Home Assistant traduzidas para português **dentro da própria janela de atualização**, usando o AI Task que você já tem.

> Já existe quem traduza por notificação, o ótimo [changelog-traduction](https://github.com/cyclope205/changelog-traduction). A diferença aqui é o lugar: a tradução aparece no diálogo.

Versão 0.1.0. Testada com AI Task falso no core 2026.12.4 e 2027.1.0b0, e vista na tela (computador e largura de celular) no 2027.1.0b0. Ainda não foi testada com IA real nem publicada.

## O que faz

- Traduz quando o usuário com idioma português abre a janela de atualização. Outros idiomas continuam iguais.
- Mostra "Traduzido automaticamente, pode conter erros", a tradução e o original recolhido no fim.
- Guarda as traduções, então cada nota é traduzida uma vez só.
- Opção "traduzir antes" (o que falhar é tentado de novo a cada hora), limite diário de chamadas, três sensores de diagnóstico e a ação `notas_ptbr.limpar_traducoes`.
- Qualquer falha mostra o original. Se demorar mais de 20 segundos, mostra o original e termina em segundo plano.

## O que não cobre

- Core e Supervisor: a janela deles só tem o link, não há texto para traduzir.
- Integrações que só informam o resumo curto (`release_summary`).
- Outros idiomas além do português do Brasil.

## Instalar

Precisa do Home Assistant 2026.12.4 ou mais novo e de uma integração de IA com AI Task, de um provedor na nuvem ou de um modelo local.

1. No Marketplace (o antigo HACS), adicione `https://github.com/dougbaptista/ha-notas-ptbr` como repositório personalizado (disponível quando for publicado) e instale. Ou copie `custom_components/notas_ptbr` para a pasta `custom_components` da sua configuração.
2. Reinicie o Home Assistant.
3. Em Configurações > Dispositivos e serviços > Adicionar integração, escolha **Notas em Português** e a entidade AI Task.

## Privacidade e segurança

- Da sua casa, vai para o provedor do AI Task **somente o texto da nota**, junto com a instrução de tradução. A nota pode citar nomes públicos de quem contribuiu com o software, e o provedor fica sabendo quais itens a casa atualiza. Com "traduzir antes" ligado, o envio acontece sem ninguém abrir a janela. Planos gratuitos de alguns provedores usam o conteúdo para melhorar os produtos. Com modelo local, nada sai da rede.
- A integração não guarda chave de API. As traduções ficam em `.storage` (até 200 notas ou 2 MB) e são apagadas pela ação de limpar ou ao remover a integração.
- A nota é texto de terceiros: o modelo é chamado sem ferramentas e a resposta é descartada se trouxer link, imagem ou HTML que não existia, mudar código ou comando, perder aviso, título, item ou número de issue, ou parecer resumida.
- A conferência é automática, mas não garante o sentido do texto. Em mudança incompatível, leia o original.

## Compatibilidade

A integração envolve o comando websocket `update/release_notes`, que não é uma API oficial. Se o Home Assistant mudar esse comando, ela não altera nada e abre um aviso em **Reparos**. Para desfazer tudo, remova a integração.

## Testar

Precisa de Docker:

```sh
sh scripts/testar.sh 2026.12.4
sh scripts/testar.sh beta
```

Os testes sobem um Home Assistant de verdade em uma pasta temporária, dentro da imagem oficial, com AI Task e aparelho falsos.

Para ver a janela na tela, há um Home Assistant de teste em [tests/ha_teste](tests/ha_teste/README.md). Os prints estão em [docs/prints](docs/prints).

## Publicar

Ainda não publicada. O repositório, o lançamento e o pedido de entrada na lista padrão são feitos pelo dono do projeto.

## Crédito

Criada por Douglas, do canal Doug Smart Home. Forks e cópias são bem-vindos e **devem manter o crédito**: preserve o arquivo [NOTICE](NOTICE) e o link para o repositório original, como pede a licença.

## Licença

[Apache 2.0](LICENSE).

## Repositório e configuração

- Categoria: pessoal
- Repositório: ainda só local (futuro `dougbaptista/ha-notas-ptbr`, público)
- Configuração local: `privado/projeto.json` (fora do git). Não há variáveis de ambiente.
