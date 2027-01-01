# Terminal and batch

## Terminal

`fly terminal data.csv` opens the file and waits for commands. A line that is just a value shows it. The Tab key completes
the names of commands, tables and columns. Write `help()` for help and `quit` to leave.

```
fly> penguins.select_rows(body_mass_g > 6000)
fly> penguins.selected_rows
{170, 186}
```

After an unfinished step, such as `if`, the prompt becomes `...` until you write its `end`. An empty line gives up on a
step that can't be read.

## Batch

`fly run report.fly` runs a script and stops. Only `print` shows anything. Words after the script's name are in the list
`arguments`, as text:

```fly
for path in arguments
  t = open(path)
  print(t.name, t.row_count)
end
```

`fly run -c "print(1 + 1)"` runs code from the command line, and `fly run -` reads it from another program.

If something goes wrong, the message goes to the error stream and the exit status is 1. Otherwise it is 0.

An Excel file works the same way. To go through all of its sheets, use `list_sheets`:

```
for name in list_sheets(arguments[1])
  t = open(arguments[1], sheet: name)
  print(t.name, t.row_count)
end
```

## From the window to batch

The window keeps the script of everything you do. Press **Save script**, and `fly run` repeats it exactly. Edits made to one
cell are recorded too, so check those before you use the script on other data. The script uses the full path of each file
you opened.
