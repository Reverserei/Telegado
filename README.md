# 🐄 TeleGado

Protótipo de coleira IoT para monitoramento de rebanho: mede temperatura, obtém a localização por GPS, mostra os dados em um aplicativo e os registra em um banco de dados.

Projeto da AV2 de **Práticas Integradas: Camada de Aplicação**.

**Equipe:** Ian Muri, Felipe Lyrio e Louise Guerreiro

## Objetivos
- Monitorar temperatura e localização dos animais
- Ajudar a identificar problemas rapidamente
- Centralizar os dados e o histórico

## Funcionalidades
- Leitura de temperatura e GPS
- LED RGB de status e alerta
- Botão power com interrupção externa (desligamento por software)
- App Android com animais, painel, histórico e gráficos
- Renomear animal e definir a faixa segura pelo app (salva na flash do ESP32)
- Botão "Localizar animal" (LED azul)
- Banco de dados SQLite com painel web e exportação em CSV

## Arquitetura
| Camada | Neste protótipo |
|---|---|
| Percepção | ESP32 Dev Kit, DHT11, GPS GY-GPS6MV2, botão e LED RGB |
| Rede | Bluetooth (ESP32 ↔ app) e Wi-Fi com HTTP (ESP32 → computador) |
| Serviço | Servidor em Python e banco de dados SQLite |
| Aplicação | App Android (MIT App Inventor) e painel web |

Os diagramas estão em [docs/diagramas.md](docs/diagramas.md).

## Estrutura do repositório
```
firmware/telegado/   código do ESP32
backend/             servidor, banco SQLite e painel web (Python)
app/                 projeto do aplicativo (.aia)
docs/                diagramas
imagens/             fotos do circuito e prints
```

## Ligações
| Componente | ESP32 |
|---|---|
| LED RGB: R / G / B (com resistores) | GPIO25 / GPIO33 / GPIO32 |
| LED RGB: comum (cátodo comum) | GND |
| DHT11: VCC / DATA / GND | 3V3 / GPIO14 / GND |
| GPS: VCC / GND | VIN (5 V) / GND |
| GPS: TX / RX | GPIO26 / GPIO27 |
| Botão power | GPIO19 e GND (pull-up interno) |

DHT11 sem módulo: usar resistor de 10 kΩ entre DATA e VCC.

## Como executar

### 1. Banco de dados e painel
É necessário ter o Python 3. Não há bibliotecas extras.
```
cd backend
python telegado_painel.py
```
Abra `http://localhost:8000`. O arquivo `telegado.db` é criado automaticamente.

### 2. ESP32
1. Na Arduino IDE, instale o suporte a placas ESP32.
2. Instale as bibliotecas **DHT sensor library for ESPx** e **TinyGPSPlus**.
3. Abra `firmware/telegado/telegado.ino`.
4. Preencha o nome e a senha do Wi-Fi (2,4 GHz) e o IP do computador (`ipconfig`).
5. Selecione **ESP32 Dev Module** e **Partition Scheme > Huge APP (3MB No OTA/1MB SPIFFS)**.
6. Grave o código.

O computador e o ESP32 precisam estar na mesma rede, e o firewall deve permitir a conexão ao painel (porta 8000) na rede privada.

### 3. Aplicativo (Android)
1. No [MIT App Inventor](https://ai2.appinventor.mit.edu), importe `app/TeleGadoV4.aia`.
2. Gere o APK em **Build** e instale no celular.
3. Pareie o celular com o dispositivo **TeleGado**.
4. No app, abra um animal e toque em **Conectar**.

## Indicações do LED
| LED | Significado |
|---|---|
| Verde | App conectado e sem alerta |
| Vermelho fixo | App desconectado e sem alerta |
| Vermelho piscando | Temperatura fora da faixa |
| Azul piscando | Localizar animal |
| Apagado | Sistema desligado pelo botão |

## Frequência dos dados
- Envio ao app: a cada 2 s
- Registro no app e no banco: cerca de 15 s, além do início de alertas

## Circuito montado
![Circuito montado](imagens/circuito/circuito.jpg.jpeg)

## Prints da aplicação

### Aplicativo
| Animais | Painel do animal |
|---|---|
| ![Animais](imagens/prints/app-animais.jpeg) | ![Painel](imagens/prints/app-painel.jpeg) |

| Histórico | Gráficos | Configurações |
|---|---|---|
| ![Histórico](imagens/prints/app-historico.jpeg) | ![Gráficos](imagens/prints/app-graficos.jpeg) | ![Configurações](imagens/prints/app-configuracoes.jpeg) |

### Painel web e banco de dados
![Painel web](imagens/prints/painel-web.png)

![Banco de dados](imagens/prints/banco-dados.png)

## Limitações do protótipo
- O DHT11 mede a temperatura do ar e apenas **simula** a medição do animal.
- O app se conecta a uma coleira por vez.
- O histórico do app e o banco do computador são independentes.
- Leituras não enviadas ao banco por falta de conexão não são recuperadas depois.
- O botão power não corta a alimentação.
- O painel não tem senha e usa HTTP: execute somente em uma rede de confiança.

## Proposta futura
Uso de **LoRaWAN** para várias coleiras (coleiras → gateway → servidor de rede → banco de dados → app), com sensor adequado à temperatura corporal e faixas definidas com orientação veterinária.
