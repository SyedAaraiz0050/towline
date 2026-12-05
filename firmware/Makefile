# Towline firmware build.
#   make host     PC runner and unit tests (gcc)
#   make test     run C unit tests
#   make target   Cortex-M4F image for QEMU mps2-an386 (arm-none-eabi-gcc)
#   make clean

CC       = gcc
ARM_CC   = arm-none-eabi-gcc
ARM_SIZE = arm-none-eabi-size
BUILD    = build

ifeq ($(OS),Windows_NT)
EXE = .exe
endif

WARN  = -std=c99 -Wall -Wextra -Wpedantic -Wconversion -Wdouble-promotion -Wshadow -Werror
CORE  = core/src/tl_fft.c core/src/tl_beam.c core/src/tl_detect.c core/src/tl_track.c \
        core/src/tl_proto.c core/src/tl_engine.c
INC   = -Icore/include -Icore/src

HOST_CFLAGS = $(WARN) -O2 -ffp-contract=off $(INC)

.PHONY: all host test target clean

all: host

host: $(BUILD)/towline_host$(EXE) $(BUILD)/test_core$(EXE)

$(BUILD)/towline_host$(EXE): $(CORE) host/main_host.c core/include/towline.h core/include/tl_params.h | $(BUILD)
	$(CC) $(HOST_CFLAGS) -o $@ $(CORE) host/main_host.c -lm

# The unit test computes a reference DFT in double, so it is exempt from -Wdouble-promotion.
$(BUILD)/test_core$(EXE): $(CORE) host/test_core.c core/include/towline.h | $(BUILD)
	$(CC) $(HOST_CFLAGS) -Wno-double-promotion -o $@ $(CORE) host/test_core.c -lm

test: $(BUILD)/test_core$(EXE)
	$(BUILD)/test_core$(EXE)

# ---- Cortex-M4F target (QEMU mps2-an386, SAM E54-class memory budget) ----
# The core is built with the same strict ISO C flags as on the host. The platform layer
# (startup, semihosting, registers) needs GNU extensions, so it uses gnu99 without -Wpedantic.
TARGET_DIR = target/mps2_an386
ARM_FLAGS  = -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard
ARM_COMMON = -O2 -ffp-contract=off -ffunction-sections -fdata-sections $(ARM_FLAGS) $(INC)
CORE_TGT_CFLAGS = $(WARN) $(ARM_COMMON)
PLAT_CFLAGS     = -std=gnu99 -Wall -Wextra -Wconversion -Wdouble-promotion -Werror $(ARM_COMMON) -I$(TARGET_DIR)
ARM_OBJ  = $(patsubst core/src/%.c,$(BUILD)/arm/%.o,$(CORE))
PLAT_OBJ = $(BUILD)/arm/startup.o $(BUILD)/arm/platform_qemu.o $(BUILD)/arm/main.o

target: $(BUILD)/towline.elf

$(BUILD)/arm/%.o: core/src/%.c core/include/towline.h core/include/tl_params.h | $(BUILD)/arm
	$(ARM_CC) $(CORE_TGT_CFLAGS) -c $< -o $@

$(BUILD)/arm/%.o: $(TARGET_DIR)/%.c $(TARGET_DIR)/platform.h core/include/towline.h | $(BUILD)/arm
	$(ARM_CC) $(PLAT_CFLAGS) -c $< -o $@

$(BUILD)/towline.elf: $(ARM_OBJ) $(PLAT_OBJ) $(TARGET_DIR)/link.ld
	$(ARM_CC) $(ARM_FLAGS) -nostartfiles --specs=nano.specs --specs=nosys.specs -T $(TARGET_DIR)/link.ld \
		-Wl,--gc-sections -Wl,-Map=$(BUILD)/towline.map -o $@ $(ARM_OBJ) $(PLAT_OBJ) -lm
	$(ARM_SIZE) $@ | tee $(BUILD)/size.txt

$(BUILD):
	mkdir -p $(BUILD)

$(BUILD)/arm:
	mkdir -p $(BUILD)/arm

clean:
	rm -rf $(BUILD)
