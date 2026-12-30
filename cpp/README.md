# Functions of the toolkit in C++

The aim is to bring the functions of QET Toolkit into [QElectroTech](https://github.com/qelectrotech/qelectrotech-source-mirror), in C++, one small pull request at a time. This folder holds the starting points, for anyone who wants to pick one up.

There is no plan for a separate C++ version of the toolkit. The Python program is the working model, where a function can be tried before it is rewritten.

| Function | State |
|---|---|
| [Wire numbers](wire-numbers/) | The rules are written and tested. The part inside QElectroTech is to be done |

Each folder has:

- what the function does, with an example;
- the rules in C++ and Qt, without windows, so they can be read and tested alone;
- a test that compares them with the Python program;
- where the function would go in QElectroTech.

## How to help

Say in [an issue](https://github.com/orlandil/QET-Toolkit/issues) which function you would like to work on, or ask for the starting point of another one of the [list](../FUNCTIONS.md). Please open the discussion with the QElectroTech developers before writing the part inside the program.

The code is written with Claude (Anthropic) and has the same license as the toolkit, GPL 2.
