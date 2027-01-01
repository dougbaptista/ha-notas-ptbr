# Home Assistant de teste

Para ver a janela de atualização na tela. É separado de qualquer casa, só responde em `127.0.0.1` do servidor de teste e usa dados fictícios: AI Task falso (devolve um texto pronto) e dois aparelhos de atualização.

## Montar

No servidor, com Docker, em `/DATA/AppData/hub-tradutor-ha`: copie o conteúdo desta pasta, ponha `custom_components/notas_ptbr` ao lado de `custom_components/hub_teste` e o `configuration.yaml` em `config/`. Depois:

```sh
docker compose up -d
sh rodar.sh          # cria a conta, adiciona a integração e salva os prints em prints/
```

## Abrir no seu computador

```sh
ssh -L 8125:127.0.0.1:8125 usuario@servidor
```

Com o túnel aberto, entre em <http://127.0.0.1:8125> com a conta de `conta-teste.exemplo.json`. As duas atualizações aparecem em Configurações.

## Remover

```sh
cd /DATA/AppData/hub-tradutor-ha
docker compose down
cd .. && sudo rm -rf /DATA/AppData/hub-tradutor-ha
```
