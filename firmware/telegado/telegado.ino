#include <WiFi.h>
#include <HTTPClient.h>
#include <BluetoothSerial.h>
#include <DHTesp.h>
#include <TinyGPSPlus.h>
#include <Preferences.h>

// ===== PREENCHA AQUI =====
const char* WIFI_NOME    = "NOME_DA_REDE";
const char* WIFI_SENHA   = "SENHA_DA_REDE";
const char* IP_COMPUTADOR = "192.168.0.100";   // IP do computador com o Python
const char* NOME_COLEIRA = "TeleGado";         // sem aspas ou barra invertida

// ===== Pinos =====
#define PINO_R     25
#define PINO_G     33
#define PINO_B     32
#define PINO_DHT   14
#define PINO_BOTAO 19
#define GPS_RX     26   // TX do GPS (RX2). Se usou o 26, troque para 26
#define GPS_TX     27   // RX do GPS (TX2). Se usou o 27, troque para 27

const bool ANODO_COMUM = false;

const unsigned long INTERVALO_ENVIO   = 2000;
const unsigned long DURACAO_LOCALIZAR = 15000;
const unsigned long INTERVALO_BANCO   = 15000;

DHTesp dht;
TinyGPSPlus gps;
HardwareSerial gpsSerial(2);
BluetoothSerial SerialBT;
Preferences memoria;

// Faixa padrao, usada ate o app enviar outra
float tempMin = 15.0;
float tempMax = 32.0;
float temperatura = NAN;

volatile bool botaoAcionado = false;   // alterada pela interrupcao
bool sistemaLigado = true;
bool tempAnormal = false;
bool localizando = false;

unsigned long inicioLocalizar = 0;
unsigned long ultimoEnvio = 0;
String comando = "";

unsigned long ultimoBanco = 0;
bool alertaAnterior = false;

// Fila de envio: o Wi-Fi roda em uma tarefa separada,
// para nao travar o Bluetooth, o LED e o botao
struct Leitura {
  char json[256];
};
QueueHandle_t filaBanco;

// ===== Interrupcao externa =====
void IRAM_ATTR interrupcaoBotao() {
  botaoAcionado = true;
}

void ligaLed(bool r, bool g, bool b) {
  digitalWrite(PINO_R, ANODO_COMUM ? !r : r);
  digitalWrite(PINO_G, ANODO_COMUM ? !g : g);
  digitalWrite(PINO_B, ANODO_COMUM ? !b : b);
}

void desligaSistema() {
  sistemaLigado = false;
  localizando = false;
  ligaLed(false, false, false);
  Serial.println("Sistema DESLIGADO");
  SerialBT.disconnect();
  delay(200);
  SerialBT.end();
}

void trataBotao() {
  if (!botaoAcionado) return;

  delay(30);   // debounce
  if (digitalRead(PINO_BOTAO) == LOW) {
    while (digitalRead(PINO_BOTAO) == LOW) {
      delay(10);
    }
    delay(50);

    if (sistemaLigado) {
      desligaSistema();
    } else {
      Serial.println("Religando...");
      delay(100);
      ESP.restart();
    }
  }
  botaoAcionado = false;
}

void tarefaBanco(void* parametro) {
  Leitura leitura;
  String url = "http://" + String(IP_COMPUTADOR) + ":8000/api/leituras";

  while (true) {
    if (xQueueReceive(filaBanco, &leitura, portMAX_DELAY) != pdTRUE) continue;

    if (WiFi.status() != WL_CONNECTED) {
      Serial.println("Banco: sem Wi-Fi, leitura nao salva.");
      continue;
    }

    HTTPClient http;
    http.setConnectTimeout(3000);
    http.setTimeout(3000);
    if (!http.begin(url)) {
      Serial.println("Banco: endereco invalido.");
      continue;
    }
    http.addHeader("Content-Type", "application/json");
    int codigo = http.POST(String(leitura.json));

    if (codigo == 201) {
      Serial.println("Banco: leitura salva!");
    } else {
      Serial.println("Banco: erro " + String(codigo) + " (confira o IP, o Python e o firewall)");
    }
    http.end();
  }
}

// Monta a leitura e coloca na fila do banco
void guardaNoBanco() {
  if (isnan(temperatura)) return;

  bool temGps = gps.location.isValid() && gps.location.age() < 5000;
  String lat = temGps ? String(gps.location.lat(), 6) : String("null");
  String lng = temGps ? String(gps.location.lng(), 6) : String("null");

  Leitura leitura;
  snprintf(leitura.json, sizeof(leitura.json),
           "{\"coleira\":\"%s\",\"temperatura\":%.1f,\"temp_min\":%.2f,\"temp_max\":%.2f,"
           "\"alerta\":%s,\"latitude\":%s,\"longitude\":%s}",
           NOME_COLEIRA, temperatura, tempMin, tempMax,
           tempAnormal ? "true" : "false", lat.c_str(), lng.c_str());

  if (xQueueSend(filaBanco, &leitura, 0) != pdTRUE) {
    Serial.println("Banco: fila cheia, leitura descartada.");
  }
}

void atualizaAlerta() {
  tempAnormal = !isnan(temperatura) &&
                (temperatura < tempMin || temperatura > tempMax);
}

bool faixaValida(float minimo, float maximo) {
  return minimo >= 0 && maximo <= 50 && minimo < maximo;
}

// Comando recebido: F;minima;maxima
void configuraFaixa(const String& texto) {
  int separador = texto.indexOf(';', 2);
  if (separador < 0) return;

  float minimo = texto.substring(2, separador).toFloat();
  float maximo = texto.substring(separador + 1).toFloat();

  if (!faixaValida(minimo, maximo)) {
    Serial.println("Faixa invalida, ignorada.");
    return;
  }

  // So grava na flash se o valor mudou
  if (minimo != tempMin || maximo != tempMax) {
    tempMin = minimo;
    tempMax = maximo;
    memoria.putFloat("min", tempMin);
    memoria.putFloat("max", tempMax);
  }
  atualizaAlerta();

  Serial.println("Faixa segura: " + String(tempMin, 1) + " a " + String(tempMax, 1));

  // Confirmacao para o app
  SerialBT.print("CFG;" + String(tempMin, 2) + ";" + String(tempMax, 2) + "\n");
}

// Comandos do app, um por linha: "L" ou "F;min;max"
void leComandos() {
  while (SerialBT.available()) {
    char c = SerialBT.read();

    if (c == '\n') {
      comando.trim();
      if (comando == "L") {
        localizando = true;
        inicioLocalizar = millis();
      } else if (comando.startsWith("F;")) {
        configuraFaixa(comando);
      }
      comando = "";
    } else if (comando.length() < 40) {
      comando += c;
    }
  }
}

// Formato: temperatura;latitude;longitude;alerta
void enviaDados() {
  temperatura = dht.getTemperature();
  atualizaAlerta();

  String msg = isnan(temperatura) ? String("ERRO") : String(temperatura, 1);

  if (gps.location.isValid() && gps.location.age() < 5000) {
    msg += ";" + String(gps.location.lat(), 6);
    msg += ";" + String(gps.location.lng(), 6);
  } else {
    msg += ";SEM;SEM";
  }
  msg += tempAnormal ? ";1" : ";0";

  Serial.println(msg);
  if (SerialBT.hasClient()) SerialBT.print(msg + "\n");
}

void atualizaLed() {
  if (localizando && millis() - inicioLocalizar >= DURACAO_LOCALIZAR) {
    localizando = false;
  }

  if (localizando) {
    ligaLed(false, false, (millis() / 200) % 2);   // azul piscando
  } else if (tempAnormal) {
    ligaLed((millis() / 300) % 2, false, false);   // vermelho piscando
  } else if (SerialBT.hasClient()) {
    ligaLed(false, true, false);                   // verde: conectado
  } else {
    ligaLed(true, false, false);                   // vermelho: desconectado
  }
}

void setup() {
  Serial.begin(115200);

  pinMode(PINO_R, OUTPUT);
  pinMode(PINO_G, OUTPUT);
  pinMode(PINO_B, OUTPUT);
  pinMode(PINO_BOTAO, INPUT_PULLUP);

  // Recupera a faixa salva na memoria flash
  memoria.begin("telegado", false);
  float minSalvo = memoria.getFloat("min", tempMin);
  float maxSalvo = memoria.getFloat("max", tempMax);
  if (faixaValida(minSalvo, maxSalvo)) {
    tempMin = minSalvo;
    tempMax = maxSalvo;
  }

  dht.setup(PINO_DHT, DHTesp::DHT11);
  gpsSerial.begin(9600, SERIAL_8N1, GPS_RX, GPS_TX);
  SerialBT.begin("TeleGado");

  // Nao use WiFi.setSleep(false) junto com o Bluetooth
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_NOME, WIFI_SENHA);

  filaBanco = xQueueCreate(5, sizeof(Leitura));
  xTaskCreate(tarefaBanco, "banco", 8192, NULL, 1, NULL);

  attachInterrupt(digitalPinToInterrupt(PINO_BOTAO), interrupcaoBotao, FALLING);

  Serial.println("Sistema LIGADO");
  Serial.println("Faixa segura: " + String(tempMin, 1) + " a " + String(tempMax, 1));
}

void loop() {
  trataBotao();

  if (!sistemaLigado) {
    delay(10);
    return;
  }

  while (gpsSerial.available()) {
    gps.encode(gpsSerial.read());
  }
  leComandos();

  if (millis() - ultimoEnvio >= INTERVALO_ENVIO) {
    ultimoEnvio = millis();
    enviaDados();

    // Salva a cada 15 s e tambem quando um alerta comeca
    bool novoAlerta = tempAnormal && !alertaAnterior;
    if (!isnan(temperatura) &&
        (novoAlerta || ultimoBanco == 0 || millis() - ultimoBanco >= INTERVALO_BANCO)) {
      ultimoBanco = millis();
      guardaNoBanco();
    }
    if (!isnan(temperatura)) alertaAnterior = tempAnormal;
  }

  atualizaLed();
}
