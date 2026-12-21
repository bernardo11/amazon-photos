# Amazon Photos Dedup

Ferramenta Python open-source para detetar **fotos e vídeos duplicados** no Amazon Photos, com armazenamento incremental em **SQLite (`state.db`)**, CLI (`amazon-dedup`) e **servidor web local** com comparador visual avançado.

> **Garantia absoluta de segurança:** esta ferramenta **NUNCA** elimina ficheiros permanentemente. Apenas chama `ap.trash(node_ids)` (move para a Reciclagem) e `ap.restore(node_ids)` (restaura da Reciclagem), sempre com confirmação explícita (`SIM`) e suporte a `--dry-run`.

---

## Funcionalidades

### 1. Arquitetura, CLI e SQLite incremental
- **Deteção em múltiplas camadas:**
  - **Exatos (MD5):** agrupamento instantâneo por hash MD5 idêntico.
  - **Visuais (pHash + Nitidez):** análise perceptual (`imagehash.phash`) para fotos tiradas no mesmo dia com nomes diferentes + cálculo de **nitidez** via variância do Laplaciano (Pillow/NumPy) para destacar automaticamente a foto mais nítida.
  - **Vídeos (`--include-videos`):** deteção por MD5 idêntico e por heurística (mesmo dia + duração e tamanho semelhantes).
- **Base de dados local `state.db` (SQLite):**
  - `media_nodes`: catálogo local + `phash` e `sharpness_score` em cache (execuções seguintes são incrementais).
  - `ignored_pairs`: pares/grupos marcados como **"Não é duplicado"** nunca mais reaparecem como pendentes.
  - `selections`: estado da revisão persistido automaticamente a cada clique.
  - `audit_log`: registo de cada lote movido para a Reciclagem com `run_id`, timestamp e `node_ids`, permitindo reverter com `amazon-dedup restore <run_id>`.
- **Migração automática:** se existirem `catalog.parquet` e `thumbnails/` de execuções anteriores, são importados automaticamente para `state.db`.
- **Workarounds preservados para Python 3.13 + `amazon-photos==0.0.97`:**
  - `SafeAmazonPhotos` contorna o bug `TypeError: 'CancelledError' object is not iterable` em `get_folders()`.
  - Força `http2=False` e concorrência controlada (`max_connections=8`) para evitar erros `401` da Amazon.
  - Suporte automático a cookies com hífen (`ubid-main`/`at-main` e `ubid-acb*`/`at-acb*`).

### 2. Servidor Web Local (`amazon-dedup serve`)
Servido exclusivamente em `127.0.0.1` (sem exposição à rede local):
- **Modo Grelha** (visão geral por níveis: *Exatos MD5*, *Idênticas pHash 0*, *Quase iguais 1–4*, *Diferentes 5+*, *Vídeos*) e **Modo Fila de Revisão** (1 grupo de cada vez com barra de progresso, poupança em tempo real e atalhos `A`, `B`, `K`, `C`, `Z`, `←`/`→`).
- **Comparador Visual HD sob pedido:**
  - Modos: `1` Lado a Lado, `2` Cortina (Antes/Depois), `3` Alternar A/B (`Espaço`), `4` Mapa de Diferenças (`mix-blend-mode: difference` com amplificação `1×–12×`).
  - **Zoom sincronizado + Pan** (roda do rato + arrastar) nas duas fotos em simultâneo.
  - Carregamento sob pedido em alta resolução (`/api/thumb/{node_id}?width=1200`) com fallback automático para a miniatura `384px` caso esteja offline.
- **Metadados comparativos:** badge *"Mais nítida"*, formato (`.HEIC`/`.JPG`/`.MP4`), diferença de tempo (`+0s`, `+1s`), diferença de tamanho (`-%`), aviso de menor resolução, ordenação por espaço poupado/data/distância e pesquisa por nome.
- **Ações seguras na UI:** exportar `to_trash.json`, mover selecionadas para a Reciclagem (modal de dupla confirmação que exige escrever `SIM` + modo Dry-Run) e painel **Histórico / Restaurar**.
- **Tema Claro/Escuro** e alternador de idioma **PT/EN**.

---

## Instalação

```bash
# 1. Criar e ativar o ambiente virtual (Python 3.11+)
python -m venv .venv
# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate

# 2. Instalar o pacote em modo editável (com dependências de desenvolvimento)
pip install -e ".[dev]"
```

---

## Configuração dos Cookies (`.env`)

1. Copia `.env.example` para `.env`:
   ```bash
   cp .env.example .env
   ```
2. Faz login em [amazon.es/photos](https://www.amazon.es/photos) (ou `.com`, `.co.uk`, etc.), abre as DevTools (`F12`) → **Application / Storage → Cookies** e preenche:
   ```env
   session-id=...
   ubid-acbes=...   # ou ubid-main para amazon.com
   at-acbes=...     # ou at-main para amazon.com
   ```
> Nunca faças commit nem partilhes o teu ficheiro `.env`.

---

## Utilização (CLI)

```bash
# Analisar catálogo de forma incremental (usa cache local se já existir)
amazon-dedup scan

# Forçar atualização completa da biblioteca incluindo vídeos e limiar pHash=6
amazon-dedup scan --refresh --phash-threshold 6 --include-videos

# Abrir a interface web local de revisão visual (http://127.0.0.1:8765)
amazon-dedup serve --port 8765

# Consultar estatísticas, grupos por rever e histórico de runs
amazon-dedup status

# Simular (dry-run) envio para a Reciclagem a partir de state.db ou to_trash.json
amazon-dedup trash --dry-run
amazon-dedup trash --from-json to_trash.json --dry-run

# Mover selecionados para a Reciclagem (pede confirmação 'SIM')
amazon-dedup trash

# Reverter / restaurar qualquer lote da Reciclagem
amazon-dedup restore <run_id> --dry-run
amazon-dedup restore <run_id>
```

---

## Desenvolvimento e Testes

```bash
pytest -v
```

A suite de testes cobre:
- Normalização de cookies (`ubid-main`/`at-main`) e extração a partir de `Copy as cURL`.
- Deteção exata por MD5, deteção visual por pHash com imagens sintéticas + score de nitidez (Laplaciano) e deteção de vídeos duplicados.
- Persistência SQLite (`media_nodes`, `ignored_pairs`, `selections`, `audit_log`) e migração automática de `catalog.parquet`.
- Endpoints REST do FastAPI com cliente mockado.
- Verificação estática de segurança garantindo que `ap.delete` nunca existe no código-fonte.

---

## Licença

MIT — ver [LICENSE](LICENSE).
