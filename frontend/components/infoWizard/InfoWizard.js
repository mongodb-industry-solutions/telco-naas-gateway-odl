"use client";

import React, { useState } from "react";
import Image from "next/image";
import { Button } from "@via-ds/components/button";
import { Dialog, DialogRoot } from "@via-ds/components/dialog";
import { Content } from "@via-ds/components/structure";
import { Tabs, TabList, Tab, TabPanels, TabPanel } from "@via-ds/components/tabs";
import { Text } from "@via-ds/components/typography";
import { Icon } from "@via-ds/icons";
import styles from "@/components/ui/ui.module.css";

// `[[1]]` in a text is the step's green number, as the page titles draw it
function withSteps(text) {
  if (typeof text !== "string" || !text.includes("[[")) return text;
  return text.split(/\[\[(\d)\]\]/).map((part, i) => (i % 2 ? <span key={i} className={`${styles.stepBadge} ${styles.stepBadgeInline} step-badge`} aria-hidden="true">{part}</span> : part));
}

const InfoWizard = ({
  tooltipText = "Learn more",
  iconGlyph = "Wizard",
  sections = [], // per page: lib/const/talkTrack.js → talkTrackFor(pathname)
}) => {
  const [selected, setSelected] = useState("tab-0");

  return (
    <DialogRoot>
      {/* Bigger button for navbars. Inside DialogRoot it is the dialog trigger. */}
      <Button style={{ margin: "5px" }}>
        <Icon glyph={iconGlyph} />
        Tell me more!
      </Button>

      <Dialog size="medium" aria-label="Info wizard">
        <Content isScrollable className="h-[500px]">
          <Tabs selectedKey={selected} onSelectionChange={setSelected}>
            <TabList aria-label="info wizard tabs">
              {sections.map((tab, tabIndex) => (
                <Tab key={`tab-${tabIndex}`}>{tab.heading}</Tab>
              ))}
            </TabList>
            <TabPanels>
              {sections.map((tab, tabIndex) => (
                <TabPanel key={`tab-${tabIndex}`}>
                  {tab.content.map((section, sectionIndex) => (
                    <div key={sectionIndex} className="mb-4">
                      {section.heading && (
                        <Text
                          textStyle="heading3"
                          style={{ marginTop: "20px", marginBottom: "10px" }}
                        >
                          {section.heading}
                        </Text>
                      )}
                      {section.body &&
                        (Array.isArray(section.body) ? (
                          <ul className="list-disc pl-6">
                            {section.body.map((item, idx) =>
                              typeof item == "object" ? (
                                <li key={idx}>
                                  {item.heading}
                                  <ul className="list-disc pl-6">
                                    {item.body?.map((subItem, idx) => (
                                      <li key={idx}>
                                        <Text textStyle="body">{subItem}</Text>
                                      </li>
                                    ))}
                                  </ul>
                                </li>
                              ) : (
                                <li key={idx}>
                                  <Text textStyle="body">{item}</Text>
                                </li>
                              )
                            )}
                          </ul>
                        ) : (
                          <Text textStyle="body">{withSteps(section.body)}</Text>
                        ))}

                      {section.image && (
                        <div className="relative w-full h-[400px] flex justify-center items-center">
                          <Image
                            src={section.image.src}
                            alt={section.image.alt}
                            fill
                            sizes="(max-width: 768px) 90vw, 600px"
                            style={{
                              objectFit: "contain",
                              objectPosition: "center",
                            }}
                          />
                        </div>
                      )}
                    </div>
                  ))}
                </TabPanel>
              ))}
            </TabPanels>
          </Tabs>
        </Content>
      </Dialog>
    </DialogRoot>
  );
};

export default InfoWizard;
