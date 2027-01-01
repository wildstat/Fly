# Fly

Statistical analysis software that is simple to use and consistent to program.

You can work in a window, in a terminal, with scripts, or from other software. All four run the same commands on
the same kind of data table, so anything you can do in one you can do in the others.

It has the data table (opening and saving data, editing it, formulas, choosing and excluding rows, summaries, and
reshaping and joining tables), GraphIt, for making graphs, one variable and two variable analysis, linear models with several columns, with reports that can be saved, designs for experiments, and an LLM panel, for saying in plain words what you want done.

## Install

These steps download Fly, install it and open it. Follow the part for your computer. Type or paste **one line at a
time**, press Return or Enter after each, and wait for it to finish. Several lines pasted at once can run together.

Fly needs Python 3.10 or later; the first steps check for it. Installing needs the internet.

### Mac

1. Go to [Fly's latest release](https://github.com/wildstat/Fly/releases/latest). Under **Assets**, press **Source code
   (zip)**. This saves `Fly-0.18.0.zip` in your Downloads folder. Leave it there, and don't unzip it.
2. Open Terminal: press Command+Space, type `Terminal` and press Return.
3. Check that you have Python:

   ```
   python3 --version
   ```

   If the number is below 3.10, or there is no Python, install it from
   [python.org](https://www.python.org/downloads/). Then open a new Terminal window and check again.
4. Make a folder for Fly to be installed in:

   ```
   python3 -m venv ~/fly-environment
   ```

5. Install Fly:

   ```
   ~/fly-environment/bin/python -m pip install ~/Downloads/Fly-0.18.0.zip
   ```

   Safari may have unzipped the file for you. If your Downloads folder has a folder named `Fly-0.18.0` and no `.zip`, leave
   `.zip` off the end of that line.

6. Open Fly:

   ```
   ~/fly-environment/bin/fly
   ```

### Windows

1. Go to [Fly's latest release](https://github.com/wildstat/Fly/releases/latest). Under **Assets**, press **Source code
   (zip)**. This saves `Fly-0.18.0.zip` in your Downloads folder. Leave it there, and don't unzip it.
2. Open PowerShell: press the Windows key, type `PowerShell` and press Enter. It should start in your home folder, such
   as `C:\Users\YourName`. If it doesn't, type `cd ~` and press Enter.
3. Check that you have Python:

   ```
   py --version
   ```

   If the number is below 3.10, or `py` is not found, install Python from
   [python.org](https://www.python.org/downloads/). Then open a new PowerShell window and check again.
4. Make a folder for Fly to be installed in:

   ```
   py -m venv fly-environment
   ```

5. Install Fly:

   ```
   fly-environment\Scripts\python -m pip install Downloads\Fly-0.18.0.zip
   ```

6. Open Fly:

   ```
   fly-environment\Scripts\fly
   ```

### Linux

1. Go to [Fly's latest release](https://github.com/wildstat/Fly/releases/latest). Under **Assets**, press **Source code
   (zip)**. This saves `Fly-0.18.0.zip` in your Downloads folder. Leave it there, and don't unzip it.
2. Open a terminal and check that you have Python 3.10 or later:

   ```
   python3 --version
   ```

3. On Ubuntu or Debian, install the part of Python that the next step needs:

   ```
   sudo apt install python3-venv
   ```

4. Make a folder for Fly to be installed in:

   ```
   python3 -m venv ~/fly-environment
   ```

5. Install Fly:

   ```
   ~/fly-environment/bin/python -m pip install ~/Downloads/Fly-0.18.0.zip
   ```

6. Open Fly:

   ```
   ~/fly-environment/bin/fly
   ```

### After installing

- **Open Fly:** Fly opens in your web browser, but runs on your computer. It uses the internet only if you ask an LLM to
  do something. If the browser doesn't open, go to the address that Fly shows.
- **Quit Fly:** press Ctrl+C in the Terminal or PowerShell window, on a Mac too.
- **Open it again later:** do only step 6.
- **Update Fly:** download the new file, then do step 5 with the new file's name.

### If something goes wrong

- **The file is not found:** check that it is in your Downloads folder, and that the name in step 5 matches it. A browser
  adds something like ` (1)` to the name when you download a file twice. Delete both copies and download it again.
- **"requires a different Python":** `fly-environment` was made with an older Python. Delete that folder, then start again
  from the step that checks Python.

## Use

`fly` below stands for the whole command in step 6, such as `~/fly-environment/bin/fly` on a Mac.

| To | Run |
| --- | --- |
| Open the window | `fly` or `fly data.csv` |
| Type commands one at a time | `fly terminal data.csv` |
| Run a script | `fly run report.fly` |
| Let other software use Fly | `fly api` |

## Learn

- [Data tables](docs/data-tables.md): the ideas, and how to work with them in the window
- [Graphs](docs/graphs.md): making graphs in GraphIt and in scripts
- [Analysis](docs/analysis.md): one variable and two variable analysis, linear models, and how the results are worked out
- [Experimental designs](docs/experimental-designs.md): planning an experiment, and seeing what a design can tell apart
- [Reports](docs/reports.md): saving results as Markdown or a web page, and making the same report again and again
- [The Fly language](docs/language.md): scripts and formulas
- [Using an LLM](docs/llm.md): telling Claude, ChatGPT or Grok what to do, and what it can see
- [Terminal and batch](docs/terminal-and-batch.md)
- [Using Fly from other software](docs/api.md): the web API and Python
- [Reference](docs/reference.md): every command and function
- [Release notes](docs/release-notes.md): what is new in each version
- [How Fly is built](docs/development.md): for people changing Fly, with the reasons for its main decisions

The sample data are measurements of 344 penguins from the
[palmerpenguins](https://github.com/allisonhorst/palmerpenguins) package, which are in the public domain (CC0).

## License

Copyright 2026 Sam Gardner.

Fly is licensed under the [Apache License 2.0](LICENSE). You can use, change and share it, including in commercial
products, if you keep the license and copyright notices. It comes with no warranty.
