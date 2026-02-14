import csv
import os
from django.core.management.base import BaseCommand
from fuel_api.models import FuelStation
from django.contrib.gis.geos import Point

class Command(BaseCommand):
    help = 'Seeds the database with fuel station data from CSV using GeoNames for coordinates'

    def handle(self, *args, **options):
        csv_file_path = 'fuel-prices-for-be-assessment.csv'
        geonames_path = 'US.txt'
        
        if not os.path.exists(csv_file_path):
            self.stdout.write(self.style.ERROR(f'CSV file not found at {csv_file_path}'))
            return
            
        if not os.path.exists(geonames_path):
            self.stdout.write(self.style.ERROR(f'GeoNames file not found at {geonames_path}'))
            return

        # Build location cache from US.txt
        location_cache = {}
        self.stdout.write("Building location cache from GeoNames...")
        
        with open(geonames_path, 'r', encoding='utf-8') as f:
            for line in f:
                parts = line.split('\t')
                if len(parts) >= 11:
                    place_name = parts[1].strip()
                    state_code = parts[10].strip()
                    f_code = parts[7].strip().upper()
                    try:
                        lat = float(parts[4].strip())
                        lng = float(parts[5].strip())
                        
                        key = (place_name.lower(), state_code.upper())
                        
                        # Weighting: PPLC > PPLA > PPLA2 > PPL > others
                        priority = 0
                        if f_code == 'PPLC': priority = 5
                        elif f_code == 'PPLA': priority = 4
                        elif f_code == 'PPLA2': priority = 3
                        elif f_code == 'PPL': priority = 2
                        elif f_code.startswith('PPL'): priority = 1
                        
                        if key not in location_cache or priority > location_cache[key]['priority']:
                            location_cache[key] = {'coords': (lat, lng), 'priority': priority}
                    except ValueError:
                        continue

        self.stdout.write(f"Loaded {len(location_cache)} locations from GeoNames.")

        # Clear existing data to ensure clean re-seed
        self.stdout.write("Deleting old station records...")
        FuelStation.objects.all().delete()

        stations_to_create = []
        
        with open(csv_file_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            count = 0
            found_coords = 0
            
            for row in reader:
                opis_id = int(row['OPIS Truckstop ID'])
                
                # City often has trailing whitespace in this CSV
                city = row['City'].strip()
                state = row['State'].strip()
                key = (city.lower(), state.upper())

                loc_data = location_cache.get(key)
                
                if loc_data:
                    lat, lng = loc_data['coords']
                    stations_to_create.append(
                        FuelStation(
                            opis_id=opis_id,
                            name=row['Truckstop Name'],
                            address=row['Address'],
                            city=city,
                            state=state,
                            rack_id=int(row['Rack ID']),
                            retail_price=float(row['Retail Price']),
                            latitude=lat,
                            longitude=lng,
                            location=Point(lng, lat, srid=4326)
                        )
                    )
                    found_coords += 1
                
                count += 1
                if count % 1000 == 0:
                   self.stdout.write(f"Processed {count} rows... Matches: {found_coords}")

        self.stdout.write(f"Bulk creating {len(stations_to_create)} stations...")
        FuelStation.objects.bulk_create(stations_to_create, ignore_conflicts=True)
        self.stdout.write(self.style.SUCCESS(f'Successfully re-seeded {len(stations_to_create)} stations with improved accuracy.'))
