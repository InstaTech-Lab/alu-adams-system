-- phpMyAdmin: run once against staging. No implicit grants.
INSERT INTO permissions (`key`,module,label,is_sensitive,is_active) VALUES
('smarteye.view','smarteye','Open AI overview',1,1),
('smarteye.camera','smarteye','View all factory cameras and incidents',1,1),
('smarteye.ask','smarteye','Ask ERP assistant',1,1),
('smarteye.locate','smarteye','Look up last verified staff sighting',1,1),
('smarteye.evidence','smarteye','View stored incident evidence',1,1),
('smarteye.export','smarteye','Download camera reports',1,1)
ON DUPLICATE KEY UPDATE module='smarteye',is_sensitive=1,is_active=1;
SELECT * FROM permissions WHERE module='smarteye';
