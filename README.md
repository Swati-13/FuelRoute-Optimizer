# Fuel API Optimization

A high-performance Django REST API that calculates the most cost-effective fueling stops for long-distance vehicle routes across the USA.

## Features

- **Globally Optimal Routing**: Uses a Directed Acyclic Graph (DAG) and Dijkstra's algorithm to find the absolute minimum fuel cost for any route, considering vehicle range and MPG.
- **High-Performance Spatial Queries**: Leveraging **PostgreSQL with PostGIS** for lightning-fast station discovery along route corridors.
- **Resilient Geocoding & Routing**: Integration with OSRM for route geometry and Nominatim for geocoding.
- **Aggressive Caching**: Uses **Redis** to cache external API responses and spatial query results to ensure sub-second response times.
- **API Documentation**: Built-in interactive documentation via Swagger UI and ReDoc.

## Technologies

- **Python 3.12+**
- **Django 5.0+**
- **Django REST Framework**
- **PostGIS** (PostgreSQL)
- **Redis**
- **NetworkX** (Graph algorithms)
- **Shapely** (Spatial logic)

## Installation & Setup

### 1. Prerequisites
Ensure you have PostgreSQL with PostGIS extension and Redis installed and running on your system.

### 2. Create Virtual Environment
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Database Configuration
Create a PostgreSQL database and enable PostGIS:
```sql
CREATE DATABASE fuel_db;
\c fuel_db;
CREATE EXTENSION postgis;
```
Update `config/settings.py` with your database credentials.

### 4. Initialize Database
```bash
python3 manage.py migrate
```

### 5. Seed Data
Download `US.txt` from GeoNames and ensure `fuel-prices-for-be-assessment.csv` is in the root directory. Then run:
```bash
python3 manage.py seed_stations
```
*Note: This script prioritizes major city coordinates for improved accuracy.*

## Running the Application

Start the development server:
```bash
python3 manage.py runserver
```

### API Endpoints

- **Route Optimization**: `GET /api/route`
  - Parameters:
    - `start_location`: Address or city name
    - `finish_location`: Address or city name
    - `range_miles`: Vehicle range in miles (default: 500)
    - `mpg`: Vehicle fuel efficiency (default: 10)
- **Swagger Documentation**: `/api/schema/swagger-ui/`
- **ReDoc Documentation**: `/api/schema/redoc/`

## Example Usage

```bash
curl "http://localhost:8000/api/route?start_location=Houston,TX&finish_location=Dallas,TX&range_miles=100"
```

## Data Sources
- **Fuel Prices**: Provided assessment CSV.
- **Coordinates**: [GeoNames.org](http://www.geonames.org/) Gazetteer for the USA.
- **Routing**: [OSRM](http://project-osrm.org/) API.
- **Geocoding**: [Nominatim](https://nominatim.org/) (OpenStreetMap).
