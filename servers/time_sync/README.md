====== for time server(192.168.1.1) ======
# install chrony
sudo apt install chrony

# setup(vi /etc/chrony/chrony.conf)
# As a "pseudo-server", if no external time sources are available, 
# trust the local hardware clock (RTC). 
# (Intended for offline/disconnected environments only!)
local stratum 10
# Allow clients in the 192.168.1.0/24 subnet to synchronize with this server.
allow 192.168.1.0/24

# enable
sudo systemctl enable --now chronyd
sudo systemctl restart chronyd


====== for time clinet(192.168.1.x) ======
# make sure systemd-timesyncd enabled：
sudo systemctl status systemd-timesyncd

# setup(sudo nano /etc/systemd/timesyncd.conf)
[Time]
NTP=192.168.1.1

# launch
sudo systemctl restart systemd-timesyncd
sudo systemctl status systemd-timesyncd
sudo timedatectl set-ntp true


