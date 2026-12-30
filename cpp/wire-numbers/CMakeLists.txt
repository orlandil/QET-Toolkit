# cmake -B build && cmake --build build && ctest --test-dir build --output-on-failure
cmake_minimum_required(VERSION 3.16)
project(wirenumbers CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
find_package(Qt6 REQUIRED COMPONENTS Core Test)

enable_testing()
add_executable(tst_wirenumbers tst_wirenumbers.cpp wirenumbers.cpp wirenumbers.h)
target_compile_definitions(tst_wirenumbers PRIVATE CASES="${CMAKE_CURRENT_SOURCE_DIR}/cases.json")
target_link_libraries(tst_wirenumbers PRIVATE Qt6::Core Qt6::Test)
add_test(NAME tst_wirenumbers COMMAND tst_wirenumbers)
