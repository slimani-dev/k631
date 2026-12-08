# Build the K631 PRO OpenRGB plugin.
#   OPENRGB_SRC  OpenRGB source tree matching the installed OpenRGB
#                (same plugin API version, same RGBController layout)
#   QT_PREFIX    root holding usr/include/<triplet>/qt5 and usr/lib/qt5/bin/moc
#                ("/" when qtbase5-dev is installed)
OPENRGB_SRC ?= ../../openrgb-src
QT_PREFIX   ?= /
TRIPLET     ?= x86_64-linux-gnu
QTINC       := $(QT_PREFIX)/usr/include/$(TRIPLET)/qt5
MOC         ?= $(QT_PREFIX)/usr/lib/qt5/bin/moc

CXXFLAGS ?= -O2
CXXFLAGS += -std=c++17 -fPIC -Wall -Wno-unused-parameter -DQT_NO_DEBUG -DQT_PLUGIN \
            -I. -I$(OPENRGB_SRC) -I$(OPENRGB_SRC)/RGBController -I$(OPENRGB_SRC)/i2c_smbus \
            -I$(OPENRGB_SRC)/net_port \
            -I$(QTINC) -I$(QTINC)/QtCore -I$(QTINC)/QtGui -I$(QTINC)/QtWidgets
LDLIBS   := -l:libQt5Widgets.so.5 -l:libQt5Gui.so.5 -l:libQt5Core.so.5 -lpthread

SRCS := K631Plugin.cpp RGBController_K631.cpp K631Device.cpp moc_K631Plugin.cpp \
        $(OPENRGB_SRC)/RGBController/RGBController.cpp
TARGET := libK631Plugin.so

all: $(TARGET)

moc_K631Plugin.cpp: K631Plugin.h
	$(MOC) $(filter -I% -D%,$(CXXFLAGS)) $< -o $@

$(TARGET): $(SRCS) K631Device.h RGBController_K631.h k631_layout.h
	$(CXX) $(CXXFLAGS) -shared -o $@ $(SRCS) $(LDLIBS)

install: $(TARGET)
	install -Dm644 $(TARGET) $(HOME)/.config/OpenRGB/plugins/$(TARGET)

clean:
	rm -f $(TARGET) moc_K631Plugin.cpp

.PHONY: all install clean
