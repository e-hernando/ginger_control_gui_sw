# Display statistics on data streams
echo "sensor"
echo "cnt clk:"; ./msg R 8060
echo "crc ok:"; ./msg R 8061
echo "crc ko:"; ./msg R 8062
echo "ecc ok:"; ./msg R 8063
echo "ecc ko:"; ./msg R 8064
echo "number of rows:"; ./msg R 8065
echo "mipi length:"; ./msg R 8066
echo "number of frames:"; ./msg R 8067
echo "surface"
echo "cnt clk:"; ./msg R C060
echo "crc ok:"; ./msg R C061
echo "crc ko:"; ./msg R C062
echo "ecc ok:"; ./msg R C063
echo "ecc ko:"; ./msg R C064
echo "number of rows:"; ./msg R C065
echo "mipi length:"; ./msg R C066
echo "number of frames:"; ./msg R C067



