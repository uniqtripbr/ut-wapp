# Documentação - Sistema UniqTrip

## Visão Geral
Sistema de atendimento via WhatsApp automatizado com suporte a 3 idiomas (PT, ES, EN), banco de dados para clientes, limite de 250 mensagens/dia e IA para interação.

## Configuração

### Variáveis de Ambiente
```bash
# Obrigatório para IA (OpenAI)
OPENAI_API_KEY=sk-...

# Evolution API (já configurado)
EVOLUTION_API_URL=http://evolution_api:8080
AUTHENTICATION_API_KEY=minha_senha_segura
```

### Portas
- API: `8000`

## Endpoints

### Clientes

#### Criar cliente
```bash
POST http://localhost:8000/clients
{
  "name": "João Silva",
  "phone": "+5511999999999",
  "email": "joao@email.com",
  "language": "pt"  # pt, es, en
}
```

#### Criar múltiplos clientes
```bash
POST http://localhost:8000/clients/bulk
{
  "clients": [
    {"name": "João", "phone": "+5511999999999", "language": "pt"},
    {"name": "Maria", "phone": "+3415999999999", "language": "es"}
  ]
}
```

#### Listar clientes
```bash
GET http://localhost:8000/clients?skip=0&limit=100
```

#### Buscar cliente por telefone
```bash
GET http://localhost:8000/clients/+5511999999999
```

### Mensagens

#### Broadcast (enviar para todos os clientes ativos)
```bash
POST http://localhost:8000/send-broadcast
```

#### Webhook (receber mensagens do WhatsApp)
```bash
POST http://localhost:8000/webhook/whatsapp
# Configure esta URL na Evolution API
```

### Estatísticas
```bash
GET http://localhost:8000/stats
```

## Configuração do WhatsApp

1. Acesse a Evolution API: http://localhost:8080
2. Use a API Key: `minha_senha_segura`
3. Crie uma instance chamada `uniqtrip`
4. Configure o webhook para: `http://uniqtrip_api:8000/webhook/whatsapp`

## Configuração da IA

O sistema usa OpenAI GPT-4 para responder automaticamente. Sem chave API, usa respostas fallback.

## Limites
- 250 mensagens por dia
- Limite reseta à meia-noite (UTC)

## Conexão via Cloudflare Tunnel
Quando configurado, os serviços serão acessíveis em:
- UniqTrip API: https://uniqtrip.seudominio.com
- Evolution API: https://wa.seudominio.com
