"""Interactive launcher for the PC holding the register."""
import os
from pathlib import Path
import subprocess
import sys

os.chdir(Path(__file__).resolve().parent)
if sys.version_info < (3, 9):
    sys.exit("Install Python 3.9 or newer, then reopen this launcher.")

def studio(*args):
    return subprocess.call([sys.executable, "studio.py", *args])

def open_register():
    print("Keep this window open while using the register. Ctrl+C stops it.")
    try: studio("serve","--browser")
    except KeyboardInterrupt: pass

def main():
    if sys.argv[1:]!=["menu"]: return open_register()
    while True:
        print("\nSketch Approval Centre\n1  Open the register on this computer\n2  Configure outgoing email\n3  Configure the local AI model\n4  Back up the register\n5  Reset an account password\n6  Ask the local AI to review all pending sketches\n0  Exit")
        choice=input("Choose an option [1]: ").strip() or "1"
        if choice=="0": return
        if choice=="1":
            open_register()
        elif choice=="2": studio("mail")
        elif choice=="3": studio("model")
        elif choice=="4": studio("backup")
        elif choice=="5": studio("password","--email",input("Account email: ").strip().lower())
        elif choice=="6": studio("review")

if __name__=="__main__":
    try: main()
    except (KeyboardInterrupt,EOFError): pass
