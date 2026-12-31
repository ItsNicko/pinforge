SIM ?= icarus
TOPLEVEL_LANG ?= verilog
SRC_DIR = $(PWD)/../src
VERILOG_SOURCES += $(SRC_DIR)/tt_um_pinforge.v
VERILOG_SOURCES += $(SRC_DIR)/pinforge_top.v
VERILOG_SOURCES += $(SRC_DIR)/engine.v
VERILOG_SOURCES += $(SRC_DIR)/prog_mem.v
VERILOG_SOURCES += $(SRC_DIR)/pin_fabric.v
VERILOG_SOURCES += $(SRC_DIR)/fifo.v
VERILOG_SOURCES += $(SRC_DIR)/host_spi.v
VERILOG_SOURCES += $(PWD)/tb.v
TOPLEVEL = tb
MODULE = test_pinforge
include $(shell cocotb-config --makefiles)/Makefile.sim
