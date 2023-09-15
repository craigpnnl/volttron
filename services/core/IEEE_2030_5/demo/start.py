import uvicorn

if __name__ == '__main__':
    uvicorn.run('inverter_control:app', log_level='debug', reload=True)