# Pantry Inventory System

A battery-powered, event-driven pantry inventory system using ESP32 camera, OpenAI Vision or a local/self-hosted provider (OpenClaw, NVIDIA NIM, Ollama) AI, and a Python backend.

> **Status:** ✅ Core system complete and ready for development
> 
> **Vision AI:** Supports OpenAI GPT-4 Vision and other providers (OpenClaw, NVIDIA NIM, Ollama)
>
> See [BUILD_STATUS.md](BUILD_STATUS.md) for detailed progress and [VISION_PROVIDERS.md](VISION_PROVIDERS.md) for AI provider configuration.

## Overview

- **ESP32 Camera Node**: Wakes on trigger (door/light), captures images, uploads to backend
- **Backend API**: FastAPI-based service for image ingestion, vision analysis, inventory management
- **Vision AI**: Choose between OpenAI GPT-4 Vision or a self-hosted provider for image analysis
- **Database**: PostgreSQL (or SQLite for dev) storing devices, captures, observations, and inventory state
- **Web UI**: React dashboard for viewing current inventory, history, and manual corrections

## Features

- **Inventory tracking** — par levels, expiry dates, low-stock alerts, product images (Open Food Facts backfill)
- **Recipe library** — save recipes with ingredients linked to your inventory
- **Meal planning** — schedule recipes per day/week; verify planned meals against pantry stock (7-day window)
- **Smart shopping list** — par-driven + meal-plan-driven items merged automatically, ready for your grocery order
- **Barcode scanning** — lookup + add to inventory
- **Household profiles** — members, dietary restrictions, nutrition targets
- **Emergency plan** — standalone 90-day food and water preparedness guide with locally saved checklist progress; plan targets are separate from pantry stock and shopping data
- **Prepping gear** — separate saved inventory for emergency equipment and supplies, searchable by item, category, location, and notes

## Custom pantry barcode labels

On **Scan Barcode**, choose **Make a Pantry Label**, enter the item name, optional package description (for example, `1 lb bag`), and number of packages. Creating the label adds that package count to inventory and generates a local Code 128 barcode with a label date. Print at actual size, then attach a copy to each like-for-like package; use the print dialog's copies setting when needed.

These `PH-…` codes are private identifiers for this Pantry Helper database. They are not UPC/EAN retail barcodes and will not resolve in another Pantry Helper database. Package count is a count of packages, not their weight. The app prints one label per creation; it does not provide label-sheet or bulk-print layouts.

Desktop and phone views of the running label flow (local QA data):

![Custom pantry barcode label at desktop size](docs/screenshots/barcode-labels/desktop.png)

![Custom pantry barcode label at phone size](docs/screenshots/barcode-labels/mobile.png)

- **Pet supplies** — add, edit, and remove dog/cat food, treats, and medicine records in the Emergency Plan, including on-hand/target amounts, units, notes, and optional expiry dates; saved in this browser only

### Emergency Plan pet supplies

Open **Emergency Plan** and scroll to **Pet supplies**. Add each item with its pet type, supply type, name, amount on hand, target amount, and unit. Notes and expiration date are optional. Use package directions for pet food quantities and follow a veterinarian’s instructions for medicines; the app does not calculate feeding plans or medication doses. These records are separate from shared pantry inventory and shopping, and remain in the current browser’s local storage.

The screenshots below use synthetic example data.

![Emergency Plan pet supplies section on desktop](docs/screenshots/emergency-plan/pet-supplies-desktop.png)

![Emergency Plan pet supplies section on mobile](docs/screenshots/emergency-plan/pet-supplies-mobile.png)

## Quick Start

### Docker (Fastest)

```bash
# 1. Configure environment
cp .env.docker.example .env
# Edit .env with your API key (OPENAI_API_KEY or vision provider_API_KEY)

# 2. Start all services
docker-compose up -d

# 3. Seed test data
docker-compose exec backend python scripts/seed_db.py seed

# 4. Access services
# - API: http://localhost:8000
# - Web UI: http://localhost:3000
# - API Docs: http://localhost:8000/docs
```

**See [DOCKER_QUICKSTART.md](DOCKER_QUICKSTART.md) for more commands**

### Automated Setup (Recommended)

```bash
# One-command setup - installs dependencies, creates venv, initializes database
./setup.sh

# Activate the virtual environment
source venv/bin/activate

# Add your Vision AI API key to backend/.env
# For OpenAI (default):
echo "VISION_PROVIDER=openai" >> backend/.env
echo "OPENAI_API_KEY=sk-your-key-here" >> backend/.env

# OR for other providers:
echo "VISION_PROVIDER=vision provider" >> backend/.env
echo "vision provider_API_KEY=your-vision provider-key-here" >> backend/.env

# Start the backend (Terminal 1)
make backend-run

# Start the web UI (Terminal 2)
make web-dev

# Run the demo to test everything (Terminal 3)
python demo.py
```

### Vision AI Provider Setup

The system supports two AI providers:

**Option 1: OpenAI GPT-4 Vision (Default)**
- Get API key from https://platform.openai.com/api-keys
- Cost: ~$0.01 per image
- Best accuracy for complex scenes

**Option 2: self-hosted / local providers (Ollama, OpenClaw gateway)**
- No per-image cost — runs on your own hardware
- Fully local, no data leaves your network

See [VISION_PROVIDERS.md](VISION_PROVIDERS.md) for detailed comparison and configuration.

### Manual Setup

Prerequisites:
- Python 3.9+
- Node.js 16+ (for web UI)
- PostgreSQL (optional; SQLite works for development)
- Redis (for Celery workers)
- PlatformIO CLI (for firmware)

### 1. Backend Setup

```bash
# Install dependencies
make backend-install

# Copy environment file and configure
cp backend/.env.example backend/.env
# Edit backend/.env with:
# - DATABASE_URL: Your database connection string
# - OPENAI_API_KEY: Your OpenAI API key
# - IMAGES_DIR: Where to store uploaded images (default: ./storage/images)

# Initialize database and seed test data
make backend-seed

# Start API server
make backend-run
```

The API will be available at `http://localhost:8000`. Visit `/docs` for interactive API documentation (Swagger UI).

**Test devices created:**
- `pantry-cam-001` - Kitchen Pantry
- `pantry-cam-002` - Garage Storage

Tokens are generated and displayed by `make backend-seed`. Keep them secret!

### 2. Web UI Setup

```bash
# Install dependencies
make web-install

# Start development server
make web-dev
```

The web UI will be available at `http://localhost:5173` and proxy API calls to the backend.

### 3. Firmware Setup (ESP32)

```bash
# Build firmware for ESP32-CAM
make firmware-build

# Upload to device (ensure device is connected via USB)
make firmware-upload

# Monitor serial output
make firmware-monitor
```

Edit `firmware/src/config/config.cpp` with:
- WiFi SSID and password
- Device ID (must match registered device in backend)
- API endpoint (e.g., `https://your-backend.com/v1/ingest`)
- API token (from device seeding)

## Architecture

See [ARCHITECTURE.md](./ARCHITECTURE.md) for detailed component descriptions, data models, and design decisions.

## API Endpoints

### Image Ingestion
- **POST** `/v1/ingest` - Upload image from ESP32
  ```bash
  curl -X POST http://localhost:8000/v1/ingest \
    -F "device_id=pantry-cam-001" \
    -F "token=<device-token>" \
    -F "timestamp=$(date -u +%Y-%m-%dT%H:%M:%S)" \
    -F "trigger_type=door" \
    -F "battery_v=4.2" \
    -F "rssi=-45" \
    -F "image=@test_image.jpg"
  ```

### Inventory
- **GET** `/v1/inventory` - Get current inventory state
  ```bash
  curl http://localhost:8000/v1/inventory | jq .
  ```
  
- **GET** `/v1/inventory/history?days=7` - Get inventory change history
  ```bash
  curl "http://localhost:8000/v1/inventory/history?days=7" | jq .
  ```
  
- **POST** `/v1/inventory/override` - Manually correct an item count
  ```bash
  curl -X POST http://localhost:8000/v1/inventory/override \
    -H "Content-Type: application/json" \
    -d '{"item_name":"peanut butter","count_estimate":3,"notes":"refilled"}'
  ```

### Prepping Gear

The separate `/gear` screen stores preparedness equipment and supplies without mixing them into the food inventory. Add, edit, search, and delete records with an item name, free-text category, quantity, optional unit/location/notes, and condition (Good, Needs attention, or Unknown).

The API provides `GET` and `POST /v1/gear`, plus `PATCH` and `DELETE /v1/gear/{gear_id}`. For local use, start the backend and web app as described above, then open `/gear`.

Desktop and mobile screenshots of the running gear register (the item shown is sample data from local QA):

![Prepping Gear inventory at desktop size](screenshots/prepping-gear/desktop.png)

![Prepping Gear inventory at mobile size](screenshots/prepping-gear/mobile.png)

### Health
- **GET** `/health` - Health check

## Project Structure

```
pantry-helper/
├── backend/                    # Python FastAPI backend
│   ├── app/
│   │   ├── api/routes/        # Ingest and inventory endpoints
│   │   ├── services/          # Vision analyzer, inventory manager
│   │   ├── workers/           # Celery background tasks
│   │   ├── models/            # Pydantic schemas
│   │   ├── db/                # Database models and config
│   │   ├── auth.py            # Token management
│   │   └── exceptions.py      # Custom exceptions
│   ├── tests/                 # Pytest test suite
│   ├── migrations/            # Alembic database migrations
│   └── requirements.txt
├── firmware/                   # ESP32-CAM firmware (C++)
│   └── src/
│       ├── camera/            # Camera module
│       ├── net/               # WiFi and HTTP upload
│       ├── power/             # Deep sleep management
│       └── sensors/           # Door/light triggers
├── web/                       # React web UI
│   └── src/
│       ├── components/        # Dashboard, charts, forms
│       └── api.js             # API client
├── .github/
│   └── copilot-instructions.md  # AI coding agent guide
├── setup.sh                   # Automated setup script
├── demo.py                    # Test/demo script
├── Makefile                   # Build commands
├── docker-compose.yml         # Full stack deployment
└── BUILD_STATUS.md            # Detailed build status
```

## Helpful Commands

### Development
```bash
make help              # Show all available commands
make backend-run       # Start API server
make web-dev           # Start web UI dev server
make backend-test      # Run test suite
python demo.py         # Run demo/test
```

### Database
```bash
make backend-migrate        # Apply migrations
make backend-migrate-down   # Rollback migration
make backend-seed           # Create test devices
```

### Firmware
```bash
make firmware-build    # Compile ESP32 code
make firmware-upload   # Flash to device
make firmware-monitor  # Serial console
```

### Docker
```bash
docker-compose up -d              # Start all services
docker-compose logs -f backend    # View logs
docker-compose down               # Stop services
```

## Testing

Run the comprehensive test suite:

```bash
cd backend
pytest tests/ -v
```

Or use the demo script to test the full flow:

```bash
python demo.py
```

This will:
1. Check API health
2. Upload a test image
3. Wait for vision processing
4. Display inventory results
│   │   └── main.py            # FastAPI app
│   ├── scripts/               # Utilities (seed_db, auth_utils)
│   ├── tests/                 # Pytest test suite
│   ├── migrations/            # Alembic database migrations
│   └── requirements.txt
├── firmware/                   # ESP32 C++ firmware
│   ├── src/
│   │   ├── main.cpp           # Entry point
│   │   ├── power/             # Sleep and power management
│   │   ├── sensors/           # Door/light trigger logic
│   │   ├── camera/            # Image capture
│   │   ├── net/               # WiFi management
│   │   ├── upload/            # HTTPS image upload
│   │   └── config/            # Device configuration
│   └── platformio.ini
├── web/                        # React web UI
│   ├── src/
│   │   ├── components/        # React components
│   │   ├── App.jsx            # Main app component
│   │   ├── api.js             # Axios client
│   │   └── index.css          # Styles
│   ├── index.html
│   ├── package.json
│   └── vite.config.js
├── ARCHITECTURE.md            # System architecture document
├── README.md
├── Makefile                   # Build automation
└── .gitignore
