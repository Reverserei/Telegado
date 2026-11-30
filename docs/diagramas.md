# Diagramas do TeleGado

## Arquitetura em camadas
```mermaid
flowchart TB
  subgraph P["1. Percepção"]
    S["DHT11, GPS e botão"] --> E["ESP32"]
    E --> L["LED RGB"]
  end
  subgraph N["2. Rede"]
    BT["Bluetooth"]
    WF["Wi-Fi / HTTP"]
  end
  subgraph V["3. Serviço"]
    PY["Servidor Python"] --> DB[("SQLite")]
  end
  subgraph A["4. Aplicação"]
    APP["App Android"]
    WEB["Painel web"]
  end
  E <--> BT
  BT <--> APP
  E --> WF
  WF --> PY
  PY --> WEB
```

## Fluxograma do ESP32
O envio ao banco é executado em uma tarefa separada, por meio de uma fila.

```mermaid
flowchart TD
  I(["Início"]) --> C["Configurar pinos, faixa salva, sensores, Bluetooth, Wi-Fi e interrupção"]
  C --> B{"Botão acionado?"}
  B -- Sim --> O{"Sistema ligado?"}
  O -- Sim --> D["Desligar LED, leituras e Bluetooth"]
  O -- Não --> R["Reiniciar ESP32"]
  D --> B
  R --> I
  B -- Não --> G{"Sistema ligado?"}
  G -- Não --> B
  G -- Sim --> H["Ler GPS e comandos do app"]
  H --> T{"Passaram 2 s?"}
  T -- Sim --> M["Ler temperatura, verificar faixa e enviar ao app"]
  M --> Q{"Hora de salvar ou novo alerta?"}
  Q -- Sim --> F["Colocar leitura na fila do banco"]
  F --> U["Atualizar LED"]
  Q -- Não --> U
  T -- Não --> U
  U --> B
```

## Proposta futura com LoRaWAN
```mermaid
flowchart LR
  C1["Coleira 1"] --> GW["Gateway"]
  C2["Coleira 2"] --> GW
  C3["Coleira N"] --> GW
  GW --> NS["Servidor LoRaWAN"]
  NS --> BD[("Banco de dados")]
  BD --> API["Serviço com login"]
  API --> APP["Aplicativo"]
```
