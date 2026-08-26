from aiohttp import web
import config

async def health_check(request):
    """Koyeb will ping this endpoint to verify the app is running."""
    return web.Response(text="Bot is running smoothly!", status=200)

async def start_web_server():
    """Starts the aiohttp web server asynchronously."""
    app = web.Application()
    app.router.add_get('/', health_check)
    
    runner = web.AppRunner(app)
    await runner.setup()
    
    site = web.TCPSite(runner, '0.0.0.0', config.PORT)
    await site.start()
    print(f"Web server started on port {config.PORT} for Health Checks.")