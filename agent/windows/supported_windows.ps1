# Which Windows versions still get security updates. Update this when Microsoft
# ships a new one (usually in the autumn): add its build and end dates.
#
# Microsoft publishes the dates for each Windows 11 version, which differ by
# edition: Home and Pro get 24 months, Enterprise and Education 36.
#   https://learn.microsoft.com/en-us/windows/release-health/windows11-release-information
# Windows 10 (builds below 22000) reached end of support on Oct 14, 2025;
# after that only PCs enrolled in paid Extended Security Updates get fixes.

$script:WindowsSupportAsOf = '2026-12-21'
$script:WindowsSupportSource = 'https://learn.microsoft.com/en-us/windows/release-health/windows11-release-information'

$script:Windows10End = [datetime]'2025-10-14'

# Newest first. Build is the "OS build" before the dot (e.g. 26200 in 26200.7462).
$script:Windows11Releases = @(
    [pscustomobject]@{ Version = '25H2'; Build = 26200; HomeProEnd = [datetime]'2027-10-12'; EnterpriseEnd = [datetime]'2028-10-10' }
    [pscustomobject]@{ Version = '24H2'; Build = 26100; HomeProEnd = [datetime]'2026-10-13'; EnterpriseEnd = [datetime]'2027-10-12' }
    [pscustomobject]@{ Version = '23H2'; Build = 22631; HomeProEnd = [datetime]'2025-11-11'; EnterpriseEnd = [datetime]'2026-11-10' }
    [pscustomobject]@{ Version = '22H2'; Build = 22621; HomeProEnd = [datetime]'2024-10-08'; EnterpriseEnd = [datetime]'2025-10-14' }
    [pscustomobject]@{ Version = '21H2'; Build = 22000; HomeProEnd = [datetime]'2023-10-10'; EnterpriseEnd = [datetime]'2024-10-08' }
)
