#include "RGBController_K631.h"
#include "k631_layout.h"

#include <chrono>

/*---------------------------------------------------------*\
| Built-in effects, in firmware order (mode code = index+1). |
| Names are the vendor app's; caps are its LedOptN flags:    |
| speed, brightness, colour (colour 0 = always multicolour). |
\*---------------------------------------------------------*/
struct K631Mode { const char* name; bool speed; bool light; bool colour; };

static const K631Mode K631_MODES[20] =
{
    { "Fixed on",           false, true, true  },
    { "Respire",            true,  true, true  },
    { "Rainbow",            true,  true, false },
    { "Flash away",         true,  true, true  },
    { "Raindrops",          true,  true, true  },
    { "Rainbow wheel",      true,  true, true  },
    { "Ripples shining",    true,  true, true  },
    { "Stars twinkle",      true,  true, true  },
    { "Shadow disappear",   true,  true, true  },
    { "Retro snake",        true,  true, true  },
    { "Neon stream",        true,  true, true  },
    { "Reaction",           true,  true, true  },
    { "Sine wave",          true,  true, true  },
    { "Retinue scanning",   true,  true, true  },
    { "Rotating windmill",  true,  true, false },
    { "Colorful waterfall", true,  true, false },
    { "Blossoming",         true,  true, false },
    { "Rotating storm",     true,  true, true  },
    { "Collision",          true,  true, true  },
    { "Perfect",            true,  true, true  },
};

/* firmware colour index 0..6 (7 = multicolour) */
static const RGBColor K631_PALETTE[7] =
{
    ToRGBColor(255,   0,   0), ToRGBColor(  0,   0, 255), ToRGBColor(  0, 255,   0),
    ToRGBColor(255, 255,   0), ToRGBColor(255,   0, 255), ToRGBColor(  0, 255, 255),
    ToRGBColor(255, 255, 255),
};
static const uint8_t MULTI = 7;

static uint8_t NearestPalette(RGBColor c)
{
    int best = 0; long bd = -1;
    for(int i = 0; i < 7; i++)
    {
        long dr = (long)RGBGetRValue(c) - RGBGetRValue(K631_PALETTE[i]);
        long dg = (long)RGBGetGValue(c) - RGBGetGValue(K631_PALETTE[i]);
        long db = (long)RGBGetBValue(c) - RGBGetBValue(K631_PALETTE[i]);
        long d  = dr * dr + dg * dg + db * db;
        if(bd < 0 || d < bd) { bd = d; best = i; }
    }
    return (uint8_t)best;
}

RGBController_K631::RGBController_K631(K631Device* d) : dev(d)
{
    name        = "Redragon K631 PRO";
    vendor      = "Redragon";
    type        = DEVICE_TYPE_KEYBOARD;
    description = "Castor K631 PRO (SinoWealth 258a:0049), k631 plugin";
    location    = "HID: " + dev->Path();
    version     = "k631";
    serial      = "";

    mode direct;
    direct.name       = "Direct";
    direct.value      = 0;
    direct.flags      = MODE_FLAG_HAS_PER_LED_COLOR;
    direct.color_mode = MODE_COLORS_PER_LED;
    modes.push_back(direct);

    for(int i = 0; i < 20; i++)
    {
        const K631Mode& m = K631_MODES[i];
        mode hw;
        hw.name  = m.name;
        hw.value = i + 1;
        hw.flags = MODE_FLAG_AUTOMATIC_SAVE;
        if(m.speed)
        {
            hw.flags     |= MODE_FLAG_HAS_SPEED;
            hw.speed_min  = 0;
            hw.speed_max  = 4;
            hw.speed      = 3;
        }
        if(m.light)
        {
            hw.flags         |= MODE_FLAG_HAS_BRIGHTNESS;
            hw.brightness_min = 0;
            hw.brightness_max = 4;
            hw.brightness     = 4;
        }
        if(m.colour)
        {
            hw.flags     |= MODE_FLAG_HAS_MODE_SPECIFIC_COLOR | MODE_FLAG_HAS_RANDOM_COLOR;
            hw.colors_min = 1;
            hw.colors_max = 1;
            hw.colors.resize(1, K631_PALETTE[0]);
            hw.color_mode = MODE_COLORS_MODE_SPECIFIC;
        }
        else
        {
            hw.color_mode = MODE_COLORS_NONE;   /* the board always runs these multicolour */
        }
        modes.push_back(hw);
    }

    SetupZones();
    ReadBoardState();

    writer = std::thread(&RGBController_K631::WriterThread, this);
}

RGBController_K631::~RGBController_K631()
{
    {
        std::lock_guard<std::mutex> g(writer_lock);
        stopping = true;
    }
    writer_cv.notify_all();
    if(writer.joinable()) writer.join();
    delete dev;
}

void RGBController_K631::SetupZones()
{
    matrix_cells.assign(K631_ROWS * K631_COLS, 0xFFFFFFFF);

    zone z;
    z.name       = "Keyboard";
    z.type       = ZONE_TYPE_MATRIX;
    z.leds_min   = K631_KEY_COUNT;
    z.leds_max   = K631_KEY_COUNT;
    z.leds_count = K631_KEY_COUNT;

    for(unsigned int i = 0; i < K631_KEY_COUNT; i++)
    {
        led l;
        l.name  = K631_KEYS[i].name;
        l.value = K631_KEYS[i].slot;
        leds.push_back(l);
        matrix_cells[K631_KEYS[i].row * K631_COLS + K631_KEYS[i].col] = i;
    }

    matrix.height = K631_ROWS;
    matrix.width  = K631_COLS;
    matrix.map    = matrix_cells.data();
    z.matrix_map  = &matrix;

    zones.push_back(z);
    SetupColors();
}

void RGBController_K631::ResizeZone(int, int)
{
}

/* Show the board's stored effect as the active OpenRGB mode. */
void RGBController_K631::ReadBoardState()
{
    std::vector<uint8_t> page;
    if(!dev->ReadPage(0x83, K631Device::SETTINGS, page)) return;
    if(page[6] != 0x5A || page[7] != 0xA5) return;

    for(int n = 1; n <= 20; n++)
    {
        mode& m      = modes[n];
        uint8_t c    = page[0x1C + 2 * n];
        uint8_t l    = page[0x1D + 2 * n];
        if(m.flags & MODE_FLAG_HAS_SPEED)      m.speed      = std::min(4, (l >> 4) & 0x07);
        if(m.flags & MODE_FLAG_HAS_BRIGHTNESS) m.brightness = std::min(4, l & 0x0F);
        if(m.flags & MODE_FLAG_HAS_MODE_SPECIFIC_COLOR)
        {
            uint8_t idx = c & 0x0F;
            if(idx == MULTI) m.color_mode = MODE_COLORS_RANDOM;
            else
            {
                m.color_mode = MODE_COLORS_MODE_SPECIFIC;
                if(idx < 7) m.colors[0] = K631_PALETTE[idx];
            }
        }
    }

    int code = page[0x0C] ? page[0x0E] : page[0x0D];
    if(code >= 1 && code <= 20) active_mode = code;
}

void RGBController_K631::DeviceUpdateLEDs()
{
    if(modes[active_mode].value != 0) return;   /* hardware effect: frames would override it */

    std::array<uint8_t, K631Device::SLOTS * 3> rgb{};
    for(size_t i = 0; i < leds.size(); i++)
    {
        unsigned int slot = leds[i].value;
        if(slot >= K631Device::SLOTS) continue;
        rgb[slot * 3 + 0] = RGBGetRValue(colors[i]);
        rgb[slot * 3 + 1] = RGBGetGValue(colors[i]);
        rgb[slot * 3 + 2] = RGBGetBValue(colors[i]);
    }
    dev->SendFrame(rgb);
}

void RGBController_K631::UpdateZoneLEDs(int)
{
    DeviceUpdateLEDs();
}

void RGBController_K631::UpdateSingleLED(int)
{
    DeviceUpdateLEDs();
}

void RGBController_K631::DeviceUpdateMode()
{
    if(modes[active_mode].value == 0)
    {
        DeviceUpdateLEDs();      /* Direct: live frame, no flash write */
        return;
    }
    {
        std::lock_guard<std::mutex> g(writer_lock);
        write_pending = true;
    }
    writer_cv.notify_all();
}

void RGBController_K631::WriterThread()
{
    std::unique_lock<std::mutex> g(writer_lock);
    while(!stopping)
    {
        writer_cv.wait(g, [this] { return write_pending || stopping; });
        if(stopping) break;

        /* wait until the slider has been still for 400 ms */
        while(write_pending && !stopping)
        {
            write_pending = false;
            writer_cv.wait_for(g, std::chrono::milliseconds(400), [this] { return write_pending || stopping; });
        }
        if(stopping) break;

        int idx = active_mode;
        g.unlock();
        if(modes[idx].value != 0) WriteHardwareMode(idx);
        g.lock();
    }
}

/* Same as the vendor app: read 0xC600, patch this mode's bytes, write it back,
   read it again.  The board switches to the effect live. */
bool RGBController_K631::WriteHardwareMode(int idx)
{
    const mode& m = modes[idx];
    int n = m.value;
    if(n < 1 || n > 20) return false;

    std::vector<uint8_t> page;
    if(!dev->ReadPage(0x83, K631Device::SETTINGS, page)) return false;
    if(page[6] != 0x5A || page[7] != 0xA5) return false;

    page.resize(1024);
    for(size_t i = K631Device::SETTINGS_LEN; i < page.size(); i++) page[i] = 0;

    page[0x0C] = 0;
    page[0x0D] = (uint8_t)n;
    if(page[0x0E] < 0x20) page[0x0E] = 0x20;

    uint8_t& c = page[0x1C + 2 * n];
    uint8_t& l = page[0x1D + 2 * n];
    if(m.flags & MODE_FLAG_HAS_MODE_SPECIFIC_COLOR)
    {
        uint8_t idx_c = (m.color_mode == MODE_COLORS_RANDOM || m.colors.empty())
                      ? MULTI : NearestPalette(m.colors[0]);
        c = (uint8_t)((c & 0xF0) | idx_c);
    }
    uint8_t sp = (m.flags & MODE_FLAG_HAS_SPEED)      ? (uint8_t)std::min(4u, m.speed)      : (uint8_t)((l >> 4) & 0x07);
    uint8_t br = (m.flags & MODE_FLAG_HAS_BRIGHTNESS) ? (uint8_t)std::min(4u, m.brightness) : (uint8_t)(l & 0x0F);
    l = (uint8_t)((sp << 4) | br);

    return dev->WriteSettings(page);
}
