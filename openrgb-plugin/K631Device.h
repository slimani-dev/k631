/*---------------------------------------------------------*\
| K631Device: raw hidraw access to the Redragon K631 PRO    |
| vendor interface (SinoWealth 258a:0049).                  |
|                                                           |
| Mirrors k631/onboard.py and ui/k631.js:                   |
|   report 8  live LED frame (never touches flash)          |
|   report 5  "read page" command, reply in report 6        |
|   report 6  settings page write (0xC600 only)             |
\*---------------------------------------------------------*/
#pragma once

#include <array>
#include <cstdint>
#include <mutex>
#include <string>
#include <vector>

class K631Device
{
public:
    static const unsigned int SLOTS        = 126;
    static const unsigned int SETTINGS     = 0xC600;
    static const unsigned int SETTINGS_LEN = 0x88;

    /* Find the vendor hidraw node (report descriptor declares report 8, 381 bytes). */
    static std::string Find();

    explicit K631Device(const std::string& path);
    ~K631Device();

    bool        IsOpen() const { return fd >= 0; }
    std::string Path()   const { return path; }

    /* live frame: rgb[slot*3 .. slot*3+2] for slots 0..125 */
    bool SendFrame(const std::array<uint8_t, SLOTS * 3>& rgb);

    /* read a 1 KB page with opcode 0x83 (settings) or 0x84 (tables) */
    bool ReadPage(uint8_t op, unsigned int page, std::vector<uint8_t>& out);

    /* write the settings page the way the vendor app does:
       06 03 C6 00 00 00 00 00 + first 0x88 bytes, rest zero; then read back */
    bool WriteSettings(const std::vector<uint8_t>& page);

private:
    bool SetFeature(const uint8_t* buf, size_t len);
    bool GetFeature(uint8_t* buf, size_t len);

    std::string path;
    int         fd = -1;
    std::mutex  lock;
};
