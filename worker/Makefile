CXX      ?= g++
CXXFLAGS ?= -std=c++17 -O2 -fPIE -fstack-protector-strong -D_FORTIFY_SOURCE=2
LDFLAGS  ?= -pie -Wl,-z,relro,-z,now
LDLIBS   := -lcurl
FUENTES  := $(wildcard src/*.cpp)

robot: $(FUENTES) src/comun.h
	$(CXX) $(CXXFLAGS) $(FUENTES) -o $@ $(LDFLAGS) $(LDLIBS)

clean:
	rm -f robot

.PHONY: clean
