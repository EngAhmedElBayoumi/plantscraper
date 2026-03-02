import time
import requests
from bs4 import BeautifulSoup
from bs4 import BeautifulSoup
from django.core.files.base import ContentFile
from scraper.models import Plant, PlantImage
import os

import logging

# Setup basic file logger
logger = logging.getLogger('scraper')
logger.setLevel(logging.INFO)
file_handler = logging.FileHandler('scraper.log')
file_handler.setFormatter(logging.Formatter('%(asctime)s - %(message)s'))
logger.addHandler(file_handler)
class PerenualScraper:
    def log(self, message):
        print(message)
        logger.info(message)

    def check_stop(self):
        if os.path.exists('stop_scraping.flag'):
            self.log("Stop signal detected. Exiting...")
            return True
        return False

    def __init__(self):
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        chrome_options = Options()
        chrome_options.add_argument("--headless")
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        self.driver = webdriver.Chrome(options=chrome_options)
        self.base_url = "https://perenual.com"

    def start_scraping_by_id(self, max_plants=10, start_id=1):
        # Clear any old stop flag at start
        if os.path.exists('stop_scraping.flag'):
            os.remove('stop_scraping.flag')

        self.log(f"Starting ID-based scraping from ID {start_id}. Goal: {max_plants} new plants.")
        
        count = 0
        current_id = start_id
        consecutive_failures = 0
        MAX_FAILURES = 20 # Skip up to 20 missing IDs before giving up

        while count < max_plants:
            if self.check_stop(): break
            
            target_url = f"{self.base_url}/plant-species-database-search-finder/species/{current_id}"
            
            # Check if this ID (URL) already exists in DB
            if Plant.objects.filter(source_url=target_url).exists():
                self.log(f"ID {current_id} already scraped. Skipping.")
                current_id += 1
                continue

            success = self.scrape_plant_details(target_url)
            
            if success:
                count += 1
                consecutive_failures = 0
                self.log(f"Progress: {count}/{max_plants} plants saved.")
            else:
                consecutive_failures += 1
                self.log(f"ID {current_id} failed or doesn't exist. Failures: {consecutive_failures}/{MAX_FAILURES}")
                
            if consecutive_failures >= MAX_FAILURES:
                self.log(f"Reached {MAX_FAILURES} consecutive failures. Stopping iteration.")
                break
                
            current_id += 1

        self.driver.quit()
        # Clean up flag after stopping
        if os.path.exists('stop_scraping.flag'):
            os.remove('stop_scraping.flag')
        return count

    def scrape_plant_details(self, url):
        self.log(f"Scraping {url}")
        self.driver.get(url)
        time.sleep(1.5)
        soup = BeautifulSoup(self.driver.page_source, 'html.parser')

        try:
            # Common Name
            h1 = soup.find('h1')
            common_name = h1.text.strip() if h1 else 'Unknown'

            # Scientific Name
            scientific_name = 'Unknown'
            if h1:
                sibling_p = h1.find_next_sibling(['p', 'div'])
                if sibling_p:
                    i_tag = sibling_p.find('i')
                    if i_tag:
                        scientific_name = i_tag.text.strip()
                        
            # Alternative Name
            h2 = soup.find('h2', class_='italic main-t-c my-2')
            alternative_name = h2.text.strip() if h2 else ''
            
            # Description
            desc_div = soup.find('div', class_='text-xs rounded-md my-2')
            description = desc_div.text.strip() if desc_div else ''
            
            # Details Extractions
            def extract_detail(label_text):
                label_h3 = soup.find(lambda tag: tag.name == "h3" and label_text in tag.text)
                if label_h3:
                    p_value = label_h3.find_next_sibling('p')
                    if p_value:
                        return p_value.text.strip()
                
                label_div = soup.find(lambda tag: tag.name == "div" and label_text in tag.text and len(tag.text) < 50)
                if not label_div:
                     label_div = soup.find(lambda tag: tag.name == "strong" and label_text in tag.text)
                     if label_div: label_div = label_div.parent

                if label_div:
                     text = label_div.text.replace(label_text, '').strip()
                     if text:
                         return text
                     next_sibling = label_div.find_next_sibling(['div', 'p', 'span'])
                     if next_sibling:
                         return next_sibling.text.strip()
                return None

            cycle = extract_detail('Cycle:')
            watering = extract_detail('Watering:')
            sunlight = extract_detail('Sun:')
            hardiness = extract_detail('Hardiness Zone:')
            flowers = extract_detail('Flowers:')
            soil = extract_detail('Soil:')
            cones = extract_detail('Cones:')
            leaf = extract_detail('Leaf:')
            growth = extract_detail('Growth Rate:')
            maintenance = extract_detail('Maintenance:')
            care = extract_detail('Care Level:')

            # New Description Sections (Watering, Sunlight, Pruning)
            def extract_section_desc(section_name):
                # Search for all h3s that contain the section name
                h3_tags = soup.find_all(lambda tag: tag.name == 'h3' and section_name in tag.text.lower())
                
                for h3 in h3_tags:
                    # The detailed section headers have h3 inside a div with 'mb-2'
                    # Grid items don't have 'mb-2'
                    header = h3.find_parent('div', class_=lambda c: c and 'capitalize' in c and 'mb-2' in c)
                    if header:
                        desc_div = header.find_next_sibling('div')
                        if desc_div:
                            import copy
                            temp_div = copy.copy(desc_div)
                            for a in temp_div.find_all('a'):
                                a.decompose()
                            return temp_div.text.strip()
                return None

            watering_desc = extract_section_desc('watering')
            sunlight_desc = extract_section_desc('sunlight')
            pruning_desc = extract_section_desc('pruning')

            # Check for duplicate by name
            name_exists = Plant.objects.filter(common_name__iexact=common_name).exists()
            sci_exists = False
            if scientific_name != 'Unknown':
                sci_exists = Plant.objects.filter(scientific_name__iexact=scientific_name).exists()

            if name_exists or sci_exists:
                self.log(f"Skipping duplicate plant by name: {common_name} ({scientific_name})")
                return False

            # Save Plant Model
            plant = Plant.objects.create(
                common_name=common_name,
                scientific_name=scientific_name,
                alternative_name=alternative_name,
                description=description,
                cycle=cycle,
                watering=watering,
                sunlight=sunlight,
                hardiness_zone=hardiness,
                flowers=flowers,
                soil=soil,
                cones=cones,
                leaf=leaf,
                growth_rate=growth,
                maintenance=maintenance,
                care_level=care,
                watering_description=watering_desc,
                sunlight_description=sunlight_desc,
                pruning_description=pruning_desc,
                source_url=url
            )
            self.log(f"Saved: {plant.common_name}")

            # Extract Images
            img_tags = soup.find_all('img')
            for img in img_tags:
                src = img.get('src')
                if src and 's3' in src and 'perenual' in src:
                    image_url = src if src.startswith('http') else 'https:' + src
                    response = requests.get(image_url)
                    if response.status_code == 200:
                        file_name = image_url.split('/')[-1].split('?')[0]
                        plant_image = PlantImage(plant=plant, source_image_url=image_url)
                        plant_image.image.save(file_name, ContentFile(response.content), save=True)
                        self.log(f"Downloaded image: {file_name}")
                    break
            return True

        except Exception as e:
            self.log(f"Error scraping {url}: {e}")
            return False
