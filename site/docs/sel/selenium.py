from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait, Select
from selenium.webdriver.support import expected_conditions as EC

opts = webdriver.ChromeOptions()
opts.add_argument("--headless=new")
driver = webdriver.Chrome(options=opts)
try:
    driver.get("https://site.com/form")
    WebDriverWait(driver, 10).until(EC.visibility_of_element_located((By.ID, "nome")))
    driver.find_element(By.ID, "nome").send_keys("Ana")
    Select(driver.find_element(By.ID, "plano")).select_by_visible_text("Pro")
    driver.find_element(By.ID, "enviar").click()
    alerta = driver.switch_to.alert
    print(alerta.text)
    alerta.accept()
    driver.switch_to.frame(driver.find_element(By.ID, "anuncio"))
    print(driver.find_element(By.TAG_NAME, "h2").text)
    driver.switch_to.default_content()
    driver.save_screenshot("tela.png")
finally:
    driver.quit()
