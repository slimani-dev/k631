#include "K631Device.h"

#include <cstring>
#include <dirent.h>
#include <fcntl.h>
#include <fstream>
#include <iterator>
#include <linux/hidraw.h>
#include <sys/ioctl.h>
#include <thread>
#include <unistd.h>

static bool contains(const std::vector<uint8_t>& hay, std::initializer_list<uint8_t> needle)
{
    std::vector<uint8_t> n(needle);
    if(hay.size() < n.size()) return false;
    for(size_t i = 0; i + n.size() <= hay.size(); i++)
    {
        if(std::memcmp(&hay[i], n.data(), n.size()) == 0) return true;
    }
    return false;
}

std::string K631Device::Find()
{
    DIR* dir = opendir("/sys/class/hidraw");
    if(!dir) return "";
    std::string found;
    while(dirent* ent = readdir(dir))
    {
        if(std::strncmp(ent->d_name, "hidraw", 6) != 0) continue;
        std::string base = std::string("/sys/class/hidraw/") + ent->d_name + "/device/";

        std::ifstream uevent(base + "uevent");
        std::string line, hid_id;
        while(std::getline(uevent, line))
        {
            if(line.rfind("HID_ID=", 0) == 0) hid_id = line;
        }
        /* HID_ID=0003:0000258A:00000049 */
        if(hid_id.find("0000258A:00000049") == std::string::npos) continue;

        std::ifstream rd(base + "report_descriptor", std::ios::binary);
        std::vector<uint8_t> desc((std::istreambuf_iterator<char>(rd)), std::istreambuf_iterator<char>());
        /* report id 8 with a 381-byte report: the LED interface */
        if(contains(desc, {0x85, 0x08}) && contains(desc, {0x96, 0x7d, 0x01}))
        {
            found = std::string("/dev/") + ent->d_name;
            break;
        }
    }
    closedir(dir);
    return found;
}

K631Device::K631Device(const std::string& p) : path(p)
{
    fd = open(path.c_str(), O_RDWR | O_CLOEXEC);
}

K631Device::~K631Device()
{
    if(fd >= 0) close(fd);
}

bool K631Device::SetFeature(const uint8_t* buf, size_t len)
{
    return ioctl(fd, HIDIOCSFEATURE(len), buf) >= 0;
}

bool K631Device::GetFeature(uint8_t* buf, size_t len)
{
    return ioctl(fd, HIDIOCGFEATURE(len), buf) >= 0;
}

bool K631Device::SendFrame(const std::array<uint8_t, SLOTS * 3>& rgb)
{
    uint8_t buf[4 + SLOTS * 3];
    buf[0] = 0x08; buf[1] = 0x0A; buf[2] = 0x7A; buf[3] = 0x01;
    std::memcpy(buf + 4, rgb.data(), rgb.size());
    std::lock_guard<std::mutex> g(lock);
    return SetFeature(buf, sizeof(buf));
}

bool K631Device::ReadPage(uint8_t op, unsigned int page, std::vector<uint8_t>& out)
{
    const uint8_t cmd[6] = { 0x05, op, (uint8_t)(page >> 8), (uint8_t)(page & 0xFF), 0, 0 };
    for(int attempt = 0; attempt < 5; attempt++)
    {
        uint8_t reply[1032] = { 0x06 };
        {
            std::lock_guard<std::mutex> g(lock);
            if(!SetFeature(cmd, sizeof(cmd))) return false;
            std::this_thread::sleep_for(std::chrono::milliseconds(60 + 40 * attempt));
            reply[0] = 0x06;
            if(!GetFeature(reply, sizeof(reply))) return false;
        }
        /* the reply echoes the command; anything else is a stale answer */
        if(reply[1] == op && reply[2] == (uint8_t)(page >> 8))
        {
            out.assign(reply + 8, reply + 8 + 1024);
            return true;
        }
    }
    return false;
}

bool K631Device::WriteSettings(const std::vector<uint8_t>& page)
{
    if(page.size() < SETTINGS_LEN) return false;
    if(page[6] != 0x5A || page[7] != 0xA5) return false;   /* never write a page that looks wrong */

    uint8_t buf[8 + 1024] = { 0x06, 0x03, 0xC6, 0x00, 0x00, 0x00, 0x00, 0x00 };
    std::memcpy(buf + 8, page.data(), SETTINGS_LEN);
    {
        std::lock_guard<std::mutex> g(lock);
        if(!SetFeature(buf, sizeof(buf))) return false;
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(80));

    std::vector<uint8_t> back;
    if(!ReadPage(0x83, SETTINGS, back)) return false;
    return std::memcmp(back.data(), page.data(), SETTINGS_LEN) == 0;
}
