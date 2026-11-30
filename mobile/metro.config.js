// Metro only sees files under mobile/ by default. The app also imports the shared contract
// (fixtures and pii_patterns.json) from ../server/contracts, so that folder is watched too.
const path = require('node:path');
const { getDefaultConfig } = require('expo/metro-config');

const config = getDefaultConfig(__dirname);
config.watchFolders = [...(config.watchFolders ?? []), path.resolve(__dirname, '..', 'server', 'contracts')];

module.exports = config;
