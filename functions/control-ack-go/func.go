package main

import (
"bytes"
"context"
"crypto/ed25519"
"encoding/hex"
"encoding/json"
"io"
"log"
"net/http"
"os"
"time"

fdk "github.com/fnproject/fdk-go"
)

var (
discordPublicKey ed25519.PublicKey
workerURL        string
statsWorkerURL   string
sharedSecret     string
)

func init() {
pubKeyHex := os.Getenv("DISCORD_PUBLIC_KEY")
keyBytes, err := hex.DecodeString(pubKeyHex)
if err != nil {
log.Printf("WARN: no se pudo decodificar DISCORD_PUBLIC_KEY: %v", err)
}
discordPublicKey = ed25519.PublicKey(keyBytes)
workerURL = os.Getenv("WORKER_URL")
statsWorkerURL = os.Getenv("STATS_WORKER_URL")
sharedSecret = os.Getenv("INTERNAL_SHARED_SECRET")
}

type interactionData struct {
Name string `json:"name"`
}

type interactionPayload struct {
Type      int             `json:"type"`
Token     string          `json:"token"`
Data      interactionData `json:"data"`
ChannelID string          `json:"channel_id"`
}

func main() {
fdk.Handle(fdk.HandlerFunc(handler))
}

func writeJSON(out io.Writer, status int, body string) {
fdk.WriteStatus(out, status)
fdk.SetHeader(out, "Content-Type", "application/json")
io.WriteString(out, body)
}

func handler(ctx context.Context, in io.Reader, out io.Writer) {
fnctx, ok := fdk.GetContext(ctx).(fdk.HTTPContext)
if !ok {
writeJSON(out, 500, `{"error":"no es una invocacion HTTP"}`)
return
}

body, err := io.ReadAll(in)
if err != nil {
writeJSON(out, 500, `{"error":"no se pudo leer el body"}`)
return
}

signature := fnctx.Header().Get("X-Signature-Ed25519")
timestamp := fnctx.Header().Get("X-Signature-Timestamp")

if signature == "" || timestamp == "" {
writeJSON(out, 401, `{"error":"missing signature headers"}`)
return
}

sigBytes, err := hex.DecodeString(signature)
if err != nil || len(discordPublicKey) == 0 {
writeJSON(out, 401, `{"error":"invalid request signature"}`)
return
}

message := append([]byte(timestamp), body...)
if !ed25519.Verify(discordPublicKey, message, sigBytes) {
writeJSON(out, 401, `{"error":"invalid request signature"}`)
return
}

var payload interactionPayload
if err := json.Unmarshal(body, &payload); err != nil {
writeJSON(out, 400, `{"error":"invalid json"}`)
return
}

switch payload.Type {
case 1:
writeJSON(out, 200, `{"type":1}`)
return
case 2:
dispararWorker(payload.Data.Name, payload.Token, payload.ChannelID)
writeJSON(out, 200, `{"type":5}`)
return
default:
writeJSON(out, 400, `{"error":"unhandled interaction type"}`)
}
}

func dispararWorker(commandName, interactionToken, channelID string) {
url := workerURL
payload := map[string]string{
"internal_action":   commandName,
"interaction_token": interactionToken,
"channel_id":        channelID,
}
if commandName == "ranking" {
url = statsWorkerURL
payload = map[string]string{"interaction_token": interactionToken}
}

jsonBody, _ := json.Marshal(payload)
req, err := http.NewRequest("POST", url, bytes.NewBuffer(jsonBody))
if err != nil {
log.Printf("Error creando request: %v", err)
return
}
req.Header.Set("Content-Type", "application/json")
req.Header.Set("x-internal-secret", sharedSecret)

client := &http.Client{Timeout: 1500 * time.Millisecond}
_, err = client.Do(req)
if err != nil {
log.Printf("Error disparando worker: %v", err)
}
}
