const fs = require('node:fs');

function isUsablePcmWav(file) {
  try {
    const buffer = Buffer.alloc(44);
    const fd = fs.openSync(file, 'r');
    const bytes = fs.readSync(fd, buffer, 0, buffer.length, 0);
    fs.closeSync(fd);
    if (bytes !== 44 || buffer.toString('ascii', 0, 4) !== 'RIFF'
      || buffer.toString('ascii', 8, 12) !== 'WAVE') return false;
    const dataBytes = buffer.readUInt32LE(40);
    return dataBytes > 0 && fs.statSync(file).size >= 44 + dataBytes;
  } catch {
    return false;
  }
}

module.exports = { isUsablePcmWav };
