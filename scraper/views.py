from django.shortcuts import render, redirect
from django.views.generic import ListView, DetailView, TemplateView
from django.http import JsonResponse
from django.conf import settings
import threading
import json
import os
import shutil

from .models import Plant, PlantImage
from .services.perenual_scraper import PerenualScraper

class DashboardView(TemplateView):
    template_name = 'scraper/dashboard.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['total_plants'] = Plant.objects.count()
        
        # Check if scraper is running
        context['is_running'] = any(t.name == 'scraper_thread' for t in threading.enumerate())
        
        # Load initial logs
        log_file = 'scraper.log'
        initial_logs = "No logs available yet. Start a job or refresh the page."
        if os.path.exists(log_file):
            try:
                with open(log_file, 'r') as f:
                    lines = f.readlines()
                    initial_logs = ''.join(lines[-100:]) # Show last 100 lines on refresh
            except:
                pass
        context['initial_logs'] = initial_logs
        
        return context

class PlantListView(ListView):
    model = Plant
    template_name = 'scraper/plant_list.html'
    context_object_name = 'plants'
    ordering = ['-created_at']
    paginate_by = 100

class PlantDetailView(DetailView):
    model = Plant
    template_name = 'scraper/plant_detail.html'
    context_object_name = 'plant'

# A simple view to trigger the scraper in a background thread
def trigger_scraping(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            max_plants = int(data.get('max_plants', 10))
        except:
            max_plants = 10
            
        def run_scraper(mp):
            # Calculate start_id based on highest ID in DB
            start_id = 1
            last_plant = Plant.objects.order_by('-source_url').first()
            if last_plant and '/species/' in last_plant.source_url:
                try:
                    # Extract ID from URL like ".../species/32"
                    last_id = int(last_plant.source_url.split('/')[-1])
                    start_id = last_id + 1
                except (ValueError, IndexError):
                    pass

            scraper = PerenualScraper()
            scraper.start_scraping_by_id(max_plants=mp, start_id=start_id)
        
        thread = threading.Thread(target=run_scraper, args=(max_plants,), name='scraper_thread')
        thread.start()
        return JsonResponse({'status': 'started', 'message': f'Scraping started in background for up to {max_plants} plants'})
    return JsonResponse({'status': 'error', 'message': 'Invalid request'})

def get_scraping_logs(request):
    log_file = 'scraper.log'
    if os.path.exists(log_file):
        with open(log_file, 'r') as f:
            lines = f.readlines()
            return JsonResponse({'logs': ''.join(lines[-50:])})
    return JsonResponse({'logs': 'No logs available yet.'})

def trigger_scraping_stop(request):
    if request.method == 'POST':
        with open('stop_scraping.flag', 'w') as f:
            f.write('stop')
        return JsonResponse({'status': 'stopping', 'message': 'Stop signal sent to scraper.'})
    return JsonResponse({'status': 'error', 'message': 'Invalid request'})

def get_scraping_status(request):
    # Check if there is an active thread named 'scraper_thread'
    is_running = any(t.name == 'scraper_thread' for t in threading.enumerate())
    return JsonResponse({'is_running': is_running})

def clear_scraping_logs(request):
    if request.method == 'POST':
        log_file = 'scraper.log'
        if os.path.exists(log_file):
            with open(log_file, 'w') as f:
                f.truncate(0)
        # Also clear stop flag if it exists
        if os.path.exists('stop_scraping.flag'):
            os.remove('stop_scraping.flag')
        return JsonResponse({'status': 'cleared'})
    return JsonResponse({'status': 'error'})

def clear_all_plants(request):
    if request.method == 'POST':
        # Delete models (PlantImage will be deleted via cascade)
        Plant.objects.all().delete()
        
        # Clean up media directory
        plants_media_path = os.path.join(settings.MEDIA_ROOT, 'plants')
        if os.path.exists(plants_media_path):
            for filename in os.listdir(plants_media_path):
                file_path = os.path.join(plants_media_path, filename)
                try:
                    if os.path.isfile(file_path) or os.path.islink(file_path):
                        os.unlink(file_path)
                    elif os.path.isdir(file_path):
                        shutil.rmtree(file_path)
                except Exception as e:
                    print(f'Failed to delete {file_path}. Reason: {e}')
                    
        return JsonResponse({'status': 'cleared'})
    return JsonResponse({'status': 'error'})
