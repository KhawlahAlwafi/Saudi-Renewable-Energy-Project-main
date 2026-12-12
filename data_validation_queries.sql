-- 1. Count all renewable energy records
SELECT COUNT(*) AS total_records
FROM renewable_projects;

-- 2. Check missing values
SELECT
    COUNT(*) FILTER (WHERE project_name IS NULL) AS missing_project_names,
    COUNT(*) FILTER (WHERE region IS NULL) AS missing_regions,
    COUNT(*) FILTER (WHERE city IS NULL) AS missing_cities
FROM renewable_projects;

-- 3. Count projects by energy type
SELECT energy_type, COUNT(*) AS project_count
FROM renewable_projects
GROUP BY energy_type;

-- 4. Check invalid capacity values
SELECT *
FROM renewable_projects
WHERE capacity_mw < 0;

-- 5. Count projects by status
SELECT project_status, COUNT(*) AS project_count
FROM renewable_projects
GROUP BY project_status;

-- 6. Check duplicate project records
SELECT
    year, source, project_name, energy_type,
    capacity_mw, project_status, region, city,
    COUNT(*) AS duplicate_count
FROM renewable_projects
GROUP BY
    year, source, project_name, energy_type,
    capacity_mw, project_status, region, city
HAVING COUNT(*) > 1;
