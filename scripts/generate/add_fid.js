// Read the GeoJSON that ogr2ogr writes (one feature per line) and write
// newline-delimited features with a sequential integer `FID` property.
const readline = require("readline");

let fid = 0;
readline
    .createInterface({ input: process.stdin, crlfDelay: Infinity })
    .on("line", (line) => {
        if (!/^\{ "type": "Feature", /.test(line)) return;
        const feature = JSON.parse(line.replace(/,\s*$/, ""));
        feature.properties.FID = fid++;
        process.stdout.write(JSON.stringify(feature) + "\n");
    })
    .on("close", () => process.stderr.write(`${fid} features\n`));
