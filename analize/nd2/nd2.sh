#pytest coverage of main and database with branches
pytest -q --cov=main --cov=database --cov-branch

#To read full report in html
coverage html 

# open it in browser for full analysis file in /htmlconv/function_index.html

